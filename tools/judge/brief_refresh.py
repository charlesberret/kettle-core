"""Capture one real Kettle brief refresh on the disposable stockroom fixture.

    python -m tools.judge.brief_refresh --provider claude --model sonnet --out RUN

RUN must be a new directory. The provider uses its normal CLI authentication.
Use --template FILE to try another refresh template against the same fixture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "brief-refresh"
REPO = Path(__file__).resolve().parents[2]
QUEUE = ".kettle/runtime/queue.json"
SESSION = ".kettle/runtime/session.json"
PROJECT = "stockroom"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def file_manifest(root: Path, *, omit_bytecode: bool = False) -> dict[str, str]:
    """Fingerprint files and links without following links out of the tree."""
    rows = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if omit_bytecode and ("__pycache__" in relative.parts or relative.suffix in {".pyc", ".pyo"}):
            continue
        name = relative.as_posix()
        if path.is_symlink():
            rows[name] = "link:" + os.readlink(path)
        elif path.is_file():
            rows[name] = digest(path.read_bytes())
        elif not path.is_dir():
            rows[name] = "special"
    return rows


def fixture_manifest(root: Path) -> dict[str, str]:
    files = file_manifest(root, omit_bytecode=True)
    for name, fingerprint in files.items():
        if fingerprint == "special" or fingerprint.startswith("link:"):
            raise ValueError(f"synthetic fixture must contain regular files: {name}")
    return files


def seed(root: Path) -> dict:
    shutil.copytree(FIXTURE / "project", root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
    (root / "desk").rename(root / ".kettle")
    (root / ".kettle/runtime").mkdir()
    queue = json.loads((FIXTURE / "queue.json").read_text(encoding="utf-8"))
    for row in queue["entries"]:
        row["path"] = str(root / row["path"])
        row["project_root"] = str(root)
    write_json(root / QUEUE, queue)
    return queue


def read_queue(path: Path):
    """Reject ambiguous writes, including duplicate names and non-JSON numeric constants."""
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")

    return json.loads(path.read_bytes(), object_pairs_hook=object_pairs, parse_constant=invalid_constant)


def queue_violations(before: dict, after) -> list[str]:
    if not isinstance(after, dict) or not isinstance(after.get("entries"), list):
        return ["queue must be an object with an entries array"]
    # Canonical JSON preserves type distinctions such as true vs 1.
    def unchanged(left, right):
        return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)

    errors = []
    if not unchanged({k: v for k, v in before.items() if k != "entries"},
                     {k: v for k, v in after.items() if k != "entries"}):
        errors.append("top-level queue fields changed")
    if len(before["entries"]) != len(after["entries"]):
        errors.append("entry count changed")
    for old, new in zip(before["entries"], after["entries"]):
        label = old["id"]
        if not isinstance(new, dict):
            errors.append(f"{label}: entry must be an object")
            continue
        if not unchanged({k: v for k, v in old.items() if k not in ("brief", "ask")},
                         {k: v for k, v in new.items() if k not in ("brief", "ask")}):
            errors.append(f"{label}: membership, order or protected entry fields changed")
        for key in ("brief", "ask"):
            text = new.get(key)
            if not isinstance(text, str) or not text.strip():
                errors.append(f"{label}: {key} must be nonempty text")
            elif text.strip() == old[key].strip():
                errors.append(f"{label}: {key} still contains its seed text")
    return errors


def _run_cli(out: Path, scratch: Path) -> int:
    # Only the parent creates this registry. Refuse accidental direct invocation
    # before Kettle can resolve its real user-level registry at import.
    expected_registry = scratch / "state/projects.json"
    if (not scratch.is_absolute() or not scratch.name.startswith("kettle-refresh-")
            or os.environ.get("DESK_PROJECTS") != str(expected_registry)
            or not expected_registry.is_file()):
        raise ValueError("worker requires a freshly seeded isolated Kettle registry")
    from kettle import cli, runtime, server

    settings = json.loads((out / "settings.json").read_text(encoding="utf-8"))
    template = out / "template.md"
    original_normalize = runtime.normalize
    original_spawn = runtime.Runtime.spawn
    with (out / "provider.log").open("w", encoding="utf-8", buffering=1) as raw, \
            (out / "events.jsonl").open("w", encoding="utf-8", buffering=1) as events:
        def observed_lines(lines):
            for line in lines:
                raw.write(line)
                yield line

        def normalize(lines, *args, **kwargs):
            return original_normalize(observed_lines(lines), *args, **kwargs)

        def spawn(instance, prompt, **kwargs):
            (out / "prompt.txt").write_text(prompt, encoding="utf-8")
            argv, cwd = runtime.isolate_turn(kwargs["cmd"], kwargs["cwd"], instance.provider)
            write_json(out / "invocation.json", {
                "argv": argv, "cwd": str(cwd), "provider": instance.provider,
                "requested_session": kwargs.get("session_id"),
                "prompt_sha256": digest(prompt.encode("utf-8")),
            })
            for event in original_spawn(instance, prompt, **kwargs):
                events.write(json.dumps(event, ensure_ascii=False) + "\n")
                yield event

        with patch.object(runtime, "normalize", normalize), patch.object(runtime.Runtime, "spawn", spawn), \
                patch.object(server, "REFRESH_BRIEFS_PROMPT", template.read_text(encoding="utf-8").removesuffix("\n")):
            return cli.main(["refresh-briefs", PROJECT, "--model", settings["curator"]["models"]["setup"]])


def _version_output(command: list[str], *, cwd: Path, env: dict) -> str:
    try:
        result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    return (result.stdout or result.stderr).strip() if result.returncode == 0 else f"exit {result.returncode}"


def check_session(root: Path, out: Path, manifest: dict, ledger: str, session: str,
                  provider: str) -> list[str]:
    """Archive only regular in-project bookkeeping and verify the single fresh turn."""
    errors = []
    for name, archive in ((SESSION, "session.json"), (ledger, "ledger.jsonl")):
        path = root / name
        # Symlinked parents have no descendant rows in the manifest.
        if (name not in manifest or manifest[name] == "special" or path.is_symlink()
                or not path.is_file() or not path.resolve().is_relative_to(root)):
            errors.append(f"missing regular Kettle {archive}")
        else:
            shutil.copyfile(path, out / archive)
    if errors:
        return errors
    try:
        session_record = json.loads((out / "session.json").read_bytes())
        turns = [json.loads(line) for line in (out / "ledger.jsonl").read_bytes().splitlines()]
    except (ValueError, UnicodeError) as exc:
        return [f"invalid Kettle session bookkeeping: {exc}"]
    if session_record != {"name": "kettle-stockroom", "provider": provider, "session_id": session}:
        errors.append("session record does not match the fresh invocation")
    prompt = out / "prompt.txt"
    if (len(turns) != 1 or not isinstance(turns[0], dict)
            or turns[0].get("role") != "refresh-briefs" or not prompt.is_file()
            or turns[0].get("message") != prompt.read_text(encoding="utf-8")):
        errors.append("ledger does not contain exactly this refresh turn")
    return errors


def capture(args, out: Path, scratch: Path) -> dict:
    from kettle.curator import DEFAULT_COMMAND, ensure_curator_settings

    harness_sha256 = digest(Path(__file__).read_bytes())
    fixture = fixture_manifest(FIXTURE)
    root = scratch / PROJECT
    before = seed(root)
    original = file_manifest(root)
    # Each provider gets different absolute paths. Normalize just the root in
    # the seeded queue before computing the comparable desk fingerprint.
    queue_bytes = json.dumps(before, sort_keys=True).replace(str(root), "{root}").encode("utf-8")
    normalized_seed = {**original, QUEUE: digest(queue_bytes)}
    seed_sha256 = digest(json.dumps(normalized_seed, sort_keys=True).encode("utf-8"))
    state = scratch / "state"
    state.mkdir()
    registry = state / "projects.json"
    write_json(registry, {"projects": [{"id": PROJECT, "name": "Stockroom", "root": str(root), "kit": "code"}]})
    settings = {"curator": {"provider": args.provider, "command": args.command or DEFAULT_COMMAND[args.provider],
                            "models": {"setup": args.model}, "effort": args.effort}}
    settings = ensure_curator_settings(settings)
    if settings["curator"]["models"]["setup"] != args.model:
        raise ValueError(f"requested model {args.model!r} is incompatible with provider {args.provider!r}")
    write_json(state / "settings.json", settings)
    write_json(out / "settings.json", settings)
    shutil.copyfile(registry, out / "registry.json")
    state_before = file_manifest(state)
    shipped = REPO / "kettle/kits/prompts/refresh-briefs.md"
    shutil.copyfile(args.template or shipped, out / "template.md")
    shutil.copyfile(root / QUEUE, out / "queue-before.json")
    write_json(out / "files-before.json", original)
    started = datetime.now(timezone.utc).isoformat()
    env = dict(os.environ, DESK_PROJECTS=str(registry))
    version = _version_output([settings["curator"]["command"], "--version"], cwd=scratch, env=env)
    checkout = _version_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], cwd=scratch, env=env)
    errors = []
    with (out / "cli.log").open("wb") as log:
        cmd = [sys.executable, "-m", "tools.judge.brief_refresh", "_run_cli", str(out), str(scratch)]
        with subprocess.Popen(cmd, cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as proc:
            try:
                code = proc.wait(timeout=args.timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                os.killpg(proc.pid, signal.SIGKILL)
                code = proc.wait()
                if isinstance(exc, KeyboardInterrupt):
                    raise
                errors.append(f"turn exceeded {args.timeout} seconds")
    if code:
        errors.append(f"Kettle CLI exited {code}")

    if file_manifest(state) != state_before:
        errors.append("isolated registry or settings changed")
    if file_manifest(FIXTURE, omit_bytecode=True) != fixture:
        errors.append("fixture source changed during capture")
    current = file_manifest(root)
    write_json(out / "files-after.json", current)
    events_file = out / "events.jsonl"
    events = []
    if events_file.exists():
        try:
            events = [json.loads(line) for line in events_file.read_text(encoding="utf-8").splitlines()]
        except (UnicodeError, ValueError) as exc:
            errors.append(f"invalid observed event stream: {exc}")
    for event in events:
        if event["t"] == "error" or event.get("error"):
            errors.append(str(event.get("error") or event.get("s")))
    completed = [e for e in events if e["t"] == "done" and not e.get("error")]
    if not completed:
        errors.append("missing successful terminal event")
    elif len(completed) > 1:
        errors.append("multiple successful terminal events for one refresh")
    sessions = set()
    reported_models = set()
    for event in events:
        if event["t"] != "model":
            continue
        event_session = event.get("session")
        if isinstance(event_session, str) and event_session.strip():
            sessions.add(event_session)
        elif event_session is not None:
            errors.append("provider reported an invalid session identity")
        label = event.get("s")
        if isinstance(label, str) and label.strip():
            reported_models.add(label)
    if len(sessions) != 1:
        errors.append("expected exactly one fresh provider session")
    session = next(iter(sessions)) if len(sessions) == 1 else None
    invoked = out / "invocation.json"
    if not invoked.exists() or json.loads(invoked.read_text())["requested_session"] is not None:
        errors.append("missing fresh invocation evidence")
    allowed = {QUEUE, SESSION}
    if isinstance(session, str) and session and Path(session).name == session:
        ledger = f".kettle/sessions/{session}.jsonl"
        allowed.add(ledger)
        errors.extend(check_session(root, out, current, ledger, session, args.provider))
    else:
        errors.append("missing usable provider session identity")
    changed = sorted(k for k in original.keys() | current.keys() if original.get(k) != current.get(k))
    for name in changed:
        if name not in allowed or current.get(name, "").startswith("link:"):
            errors.append(f"protected file changed: {name}")

    queue_file = root / QUEUE
    if queue_file.is_file() and not queue_file.is_symlink() and queue_file.resolve().is_relative_to(root):
        shutil.copyfile(queue_file, out / "queue-after.json")
        try:
            after = read_queue(queue_file)
        except (UnicodeError, ValueError) as exc:
            errors.append(f"invalid resulting queue: {exc}")
        else:
            errors.extend(queue_violations(before, after))
    else:
        errors.append("missing regular output queue")
    return {"valid": not errors, "errors": errors, "provider": args.provider, "model": args.model,
            "reported_models": sorted(reported_models),
            "provider_version": version, "git_head": checkout, "cli_exit": code, "session": session,
            "started": started, "ended": datetime.now(timezone.utc).isoformat(),
            "fixture_manifest": fixture, "seed_sha256": seed_sha256,
            "harness_sha256": harness_sha256,
            "template_sha256": digest((out / "template.md").read_bytes()),
            "changed_files": changed, "entry_count": len(before["entries"])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=["claude", "chatgpt", "cli"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="")
    parser.add_argument("--command", help="provider executable override (for an offline compatible stub)")
    parser.add_argument("--template", type=Path, help="complete refresh template to compare")
    parser.add_argument("--out", type=Path, required=True, help="new directory for this capture")
    parser.add_argument("--timeout", type=int, default=600, help="maximum seconds for the whole refresh")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    out = args.out.resolve()
    if out.is_relative_to(FIXTURE):
        parser.error("--out must be outside the fixture")
    try:
        out.mkdir(parents=True, mode=0o700, exist_ok=False)
    except OSError as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        return 1
    try:
        with tempfile.TemporaryDirectory(prefix="kettle-refresh-") as tmp:
            report = capture(args, out, Path(tmp).resolve())
    except (ValueError, OSError) as exc:
        report = {"valid": False, "errors": [str(exc)], "provider": args.provider, "model": args.model}
    write_json(out / "result.json", report)
    print(f"{'VALID' if report['valid'] else 'INVALID'} {out / 'result.json'}")
    for error in report["errors"]:
        print(error, file=sys.stderr)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "_run_cli":
        sys.exit(_run_cli(Path(sys.argv[2]), Path(sys.argv[3])))
    sys.exit(main())
