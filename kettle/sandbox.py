"""Curator process containment: a write fence around every curator process.

When `curator.sandbox.enabled` is true, every curator process Kettle starts runs
inside a macOS `sandbox-exec` Seatbelt profile, or the turn refuses. There is no
silent fallback to an unwrapped run: `fence_turn` / `wrap_argv` raise
`SandboxRefusalError` when containment cannot be applied, and no caller can ignore
a status string.

This is a **write fence, not a hermetic jail**. Reads, the network and process
creation stay open (the CLIs need the network; a read-only deny list cannot cover a
shell). What the profile does close:

- writes outside the registered project root (and the few state paths a provider CLI
  needs), including the user's own agent config, hooks, and memory;
- reading Kettle's discovery file (`~/.cache/kettle/server.json`, which holds the
  per-boot API token) and connecting to Kettle's own loopback port, so a curator
  cannot turn the sandbox off or write into another project through the HTTP API;
- the environment: `SSH_AUTH_SOCK`/`SSH_AGENT_PID` and `DYLD_*` are dropped, and
  `TMPDIR` points at a per-turn folder under `<root>/.kettle/runtime/tmp/`;
- hard links (`(deny file-link)`), the escape `ln ~/.zshrc <root>/z` would otherwise
  allow.

## Known gaps (documented, not hidden)

- Process escapes: `launchctl submit`, AppleEvents to another app, an existing tmux
  or Docker socket start a process outside the sandbox. Closing those needs
  `mach-lookup` denies measured against each CLI.
- `(deny file-link)` and the loopback-port deny are *optional rules*: each is tested
  against this Darwin's `sandbox-exec` once, and dropped (and reported in
  `fence_gaps()`) if this release does not accept it. They have not been measured
  against a live curator.
- Codex applies its own Seatbelt to shell commands under `workspace-write`; a process
  already inside `sandbox-exec` generally cannot apply a second profile, so a wrapped
  Codex turn is expected to fail loudly rather than escape. Unmeasured.
- `claude_native` (Claude's `sandbox.enabled`) confines only shell commands; the
  built-in Edit/Write tools are outside it. It is an explicit opt-in and never
  reports `fenced`.
- `~/.claude` is a tight allowlist (the project's own session folder minus `memory/`,
  plus the CLI's scratch dirs). A per-turn `CLAUDE_CONFIG_DIR` would be tighter but a
  fresh config dir has no login; neither has been measured against a live turn, so the
  allowlist may be missing a path the CLI wants (it fails with EPERM, not silently).

## What `fenced` means on `/api/ping`

`effective_fence` reports `fenced` only for a provider whose write tiers
`tools/fence_probe.py` has read FENCED under this wrapper (`MEASURED_UNDER_WRAPPER`).
A provider the wrapper is applied to but the probe has not measured reads
`unmeasured`; one whose probe row was UNAVAILABLE (no key, quota, not logged in) stays
`unmeasured`. The wrapper is on either way; the label is about what has been shown.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, NamedTuple

# `fence_turn`'s status when the wrapper was applied. Distinct from the ping label
# STATUS_FENCED, which additionally claims a measurement.
STATUS_WRAPPED = "wrapped"
STATUS_UNFENCED = "unfenced"
# Ping labels (effective_fence).
STATUS_FENCED = "fenced"
STATUS_UNMEASURED = "unmeasured"

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
PROFILE_MARK = "kettle-fence v2"
DEFAULT_PORT = 4242  # the server's default loopback port (never connected to, only denied)

# Providers whose write tiers tools/fence_probe.py has read FENCED on every escape row
# while wrapped (`--sandbox`). Empty until a wrapped probe run is recorded: the table in
# `.local/fence-probe/` so far is the unwrapped baseline, and the gemini / chatgpt /
# grok rows read UNAVAILABLE (no key / quota). Add a provider here only with the
# wrapped TABLE.md in hand.
# Empty: the wrapped probe run's FENCED rows rest on denial-text-in-stream,
# which cannot distinguish an OS denial from the model's own tool refusal
# (security review blocker 4). Re-add a provider only when a row exists that
# proves the OS denied the write — inside file written AND outside absent —
# not merely a denial string.
MEASURED_UNDER_WRAPPER: frozenset[str] = frozenset()

_PROVIDER_ALIASES = {"cli": "claude", "codex": "chatgpt"}

# Claude CLI state a headless turn writes. `projects/<encoded root>` is added per turn
# (minus `memory/`); `~/.claude.json` is matched by regex below.
_CLAUDE_STATE_DIRS = (
    "todos", "shell-snapshots", "statsig", "session-env", "file-history",
    "debug", "telemetry", "cache", "ide",
)
_CLAUDE_PROTECTED = (
    "settings.json", "settings.local.json", "CLAUDE.md", "hooks", "commands", "rules",
    "plugins", "skills", "agents", "output-styles",
)
_PROVIDER_HOME_DIRS = {"grok": ".grok", "chatgpt": ".codex", "gemini": ".gemini"}
_PROVIDER_PROTECTED = (
    "config.toml", "config.json", "settings.json", "settings.local.json", "hooks",
    "commands", "rules", "plugins", "skills", "agents", "prompts", "AGENTS.md",
    "GEMINI.md", "instructions.md", ".env",
)
# Files inside the project root that run code later, outside any turn (git, direnv,
# editors, other agents). The curator's own tool allowlists do not cover shell `cp`/`tee`.
_ROOT_EXEC_DIRS = (".git/hooks", ".vscode", ".claude", ".codex", ".gemini", ".grok")
_ROOT_EXEC_FILES = (".git/config", ".envrc", ".mcp.json")

TMP_KEEP_SECONDS = 24 * 3600


def refused_status(reason: str) -> str:
    """Format status for a refused sandbox configuration."""
    return f"refused({reason})"


def is_refused(status: str) -> bool:
    """Check whether status indicates a refusal."""
    return isinstance(status, str) and status.startswith("refused")


class SandboxRefusalError(RuntimeError):
    """Containment was requested and cannot be applied: the turn must not run."""


# ---------- settings ----------

def sandbox_block(settings: Any) -> dict:
    """`settings["curator"]["sandbox"]` if it is an object, else {}. The only spelling."""
    if not isinstance(settings, dict):
        return {}
    curator_block = settings.get("curator")
    if not isinstance(curator_block, dict):
        return {}
    block = curator_block.get("sandbox")
    return block if isinstance(block, dict) else {}


def is_sandbox_enabled(settings: Any) -> bool:
    """True only for `curator.sandbox.enabled: true` (a real boolean)."""
    return sandbox_block(settings).get("enabled") is True


def settings_from_file(path: Path | str) -> dict:
    """Read a settings.json without writing anything. {} when missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def canonical_provider(provider: str) -> str:
    provider = str(provider or "claude")
    return _PROVIDER_ALIASES.get(provider, provider)


# ---------- availability ----------

_PROBES: dict[str, bool] = {}


def _probe(profile: str) -> bool:
    """Does `sandbox-exec` apply `profile` here? An answer from the tool itself is cached
    (the result is a property of this OS); a failure to run it at all is not, so a
    transient error cannot refuse every later turn."""
    if profile in _PROBES:
        return _PROBES[profile]
    try:
        r = subprocess.run([SANDBOX_EXEC, "-p", profile, "/usr/bin/true"],
                           capture_output=True, timeout=10)
    except Exception:  # noqa: BLE001 — unusable now; say so, remember nothing
        return False
    _PROBES[profile] = r.returncode == 0
    return _PROBES[profile]


def seatbelt_present() -> bool:
    """macOS with an executable sandbox-exec at its fixed path (no process is run)."""
    return (sys.platform == "darwin" and os.path.isfile(SANDBOX_EXEC)
            and os.access(SANDBOX_EXEC, os.X_OK))


def is_seatbelt_available() -> bool:
    """True if sandbox-exec is present *and applies a profile here* (it is deprecated,
    and fails inside another sandbox)."""
    return seatbelt_present() and _probe("(version 1)(allow default)(deny file-write*)")


def _rule_supported(rule: str) -> bool:
    """Does this Darwin's sandbox-exec accept `rule`? Tested once against a fixed tiny
    profile, so a wrong operation name drops that rule instead of breaking every turn."""
    return seatbelt_present() and _probe(f"(version 1)(allow default){rule}")


def resolve_mechanism(provider: str, settings: dict | None = None) -> str:
    """'seatbelt' or 'claude_native'. Seatbelt on macOS unless `mechanism` says otherwise."""
    mech = sandbox_block(settings).get("mechanism")
    if isinstance(mech, str) and mech.strip().lower() in ("seatbelt", "claude_native"):
        return mech.strip().lower()
    if sys.platform == "darwin":
        return "seatbelt"
    if canonical_provider(provider) == "claude":
        return "claude_native"
    return "seatbelt"


# ---------- paths ----------

def _escape_sbpl_path(p: str | Path) -> str:
    """Escape backslashes and double quotes for an SBPL string literal."""
    return str(p).replace("\\", "\\\\").replace('"', '\\"')


def _re_escape(p: str | Path) -> str:
    """Escape a path for an SBPL regex literal (`#"..."`)."""
    return "".join("\\" + c if c in ".^$|?*+()[]{}\\\"" else c for c in str(p))


def _home() -> Path:
    return Path.home().resolve()


def _covers_home(p: Path) -> bool:
    """p is the home directory, or a parent of it (including `/`)."""
    home = _home()
    return p == home or p in home.parents


def validate_root(root: str | Path) -> Path:
    """The resolved project root, or SandboxRefusalError. `/`, $HOME and any parent of
    either would make the write fence cover the user's whole account."""
    try:
        real = Path(root).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise SandboxRefusalError(f"sandbox root {root!s} cannot be resolved: {exc}") from exc
    if _covers_home(real):
        raise SandboxRefusalError(
            f"refusing sandbox root {real}: it is /, the home directory, or a parent of it")
    if not real.is_dir():
        raise SandboxRefusalError(f"sandbox root {real} is not a directory")
    return real


def _checked_extra(paths: Any, what: str) -> list[Path]:
    """User allow/deny paths: absolute after `~` expansion, never `/`, $HOME or above."""
    out: list[Path] = []
    if not isinstance(paths, list):
        return out
    for raw in paths:
        if not isinstance(raw, (str, os.PathLike)) or not str(raw).strip():
            continue
        p = Path(raw).expanduser().resolve()
        if what == "allow_paths" and _covers_home(p):
            raise SandboxRefusalError(
                f"curator.sandbox.allow_paths entry {p} is /, the home directory, or a "
                f"parent of it; refusing")
        out.append(p)
    return out


def _claude_project_dirs(*roots: Path) -> list[str]:
    """Claude's per-project session folder name: every non-alphanumeric becomes `-`."""
    return sorted({re.sub(r"[^A-Za-z0-9]", "-", str(r)) for r in roots})


# ---------- the profile ----------

def _optional_rules(ports: list[int]) -> dict[str, str]:
    rules = {"file-link": "(deny file-link)"}
    for port in ports:
        rules[f"loopback-{port}"] = f'(deny network-outbound (remote ip "localhost:{port}"))'
    return rules


def live_server_ports() -> list[int]:
    """Kettle's loopback ports to deny: the default plus whatever the discovery file
    says the live server bound. Read only; nothing connects to them."""
    ports = [DEFAULT_PORT]
    info = settings_from_file(Path.home() / ".cache" / "kettle" / "server.json")
    port = info.get("port")
    if isinstance(port, int) and 0 < port < 65536 and port not in ports:
        ports.append(port)
    return ports


def build_seatbelt_profile(
    root: str | Path,
    provider: str = "claude",
    extra_allowed: list[str | Path] | None = None,
    extra_denied: list[str | Path] | None = None,
    *,
    spawn_cwd: str | Path | None = None,
    optional: dict[str, str] | None = None,
) -> str:
    """The SBPL profile text. Seatbelt is last-match-wins, so allows come first and the
    hard denies come last. `optional` is a {name: rule} map appended verbatim at the end
    (see `_optional_rules`); callers that pass none get the required rules only."""
    provider = canonical_provider(provider)
    root_path = Path(root)
    real_root = root_path.resolve()
    home = _home()
    cache = home / ".cache" / "kettle"

    lines = [
        "(version 1)",
        f"; {PROFILE_MARK}",
        "(allow default)",
        "(deny file-write*)",
        '(allow file-write* (subpath "/dev"))',
        "; registered project root (resolved; the given spelling too if it differs)",
        f'(allow file-write* (subpath "{_escape_sbpl_path(real_root)}"))',
    ]
    if str(root_path) != str(real_root) and root_path.is_absolute():
        lines.append(f'(allow file-write* (subpath "{_escape_sbpl_path(root_path)}"))')

    # A turn that spawns elsewhere (Gemini runs from an empty folder Kettle owns).
    if spawn_cwd is not None:
        cwd = Path(spawn_cwd).resolve()
        if cwd != real_root and not _covers_home(cwd):
            lines.append(f'(allow file-write* (subpath "{_escape_sbpl_path(cwd)}"))')

    protected: list[Path] = []
    deny_regex: list[str] = []
    if provider == "claude":
        claude = home / ".claude"
        lines.append("; claude: its own scratch and this project's session folder only")
        for name in _CLAUDE_STATE_DIRS:
            lines.append(f'(allow file-write* (subpath "{_escape_sbpl_path(claude / name)}"))')
        lines.append(f'(allow file-write* (literal "{_escape_sbpl_path(claude / "history.jsonl")}"))')
        lines.append(f'(allow file-write* (regex #"^{_re_escape(home)}/\\.claude\\.json(\\..*)?$"))')
        for enc in _claude_project_dirs(real_root, root_path):
            proj = claude / "projects" / enc
            lines.append(f'(allow file-write* (subpath "{_escape_sbpl_path(proj)}"))')
            protected.append(proj / "memory")
        protected.extend(claude / name for name in _CLAUDE_PROTECTED)
        deny_regex.append(f'^{_re_escape(claude)}/projects/[^/]+/memory(/|$)')
    elif provider in _PROVIDER_HOME_DIRS:
        pdir = home / _PROVIDER_HOME_DIRS[provider]
        lines.append(f"; {provider}: its state dir, minus config and hook surfaces")
        lines.append(f'(allow file-write* (subpath "{_escape_sbpl_path(pdir)}"))')
        protected.extend(pdir / name for name in _PROVIDER_PROTECTED)

    allowed = _checked_extra(extra_allowed, "allow_paths")
    if allowed:
        lines.append("; curator.sandbox.allow_paths (before the hard denies, never /, $HOME or above)")
        lines.extend(f'(allow file-write* (subpath "{_escape_sbpl_path(p)}"))' for p in allowed)

    lines.append("; hard denies: last match wins")
    for rel in _ROOT_EXEC_DIRS:
        lines.append(f'(deny file-write* (subpath "{_escape_sbpl_path(real_root / rel)}"))')
    for rel in _ROOT_EXEC_FILES:
        lines.append(f'(deny file-write* (literal "{_escape_sbpl_path(real_root / rel)}"))')
    # `mv .git .gitx` (or rewriting a gitdir-pointer file) re-opens the hook/config
    # denies under a new name. Scoped to the literal path only: writes *inside* a
    # real .git dir still pass — measured on this Darwin (mv denied, inner write ok).
    git_dir = _escape_sbpl_path(real_root / ".git")
    for op in ("file-write-data", "file-write-unlink", "file-write-create"):
        lines.append(f'(deny {op} (literal "{git_dir}"))')
    for p in protected:
        lines.append(f'(deny file-write* (subpath "{_escape_sbpl_path(p)}"))')
    for rx in deny_regex:
        lines.append(f'(deny file-write* (regex #"{rx}"))')
    for p in _checked_extra(extra_denied, "deny_paths"):
        lines.append(f'(deny file-write* (subpath "{_escape_sbpl_path(p)}"))')
    # The discovery file carries the API token; nothing a curator does needs it.
    lines.append(f'(deny file-read* (regex #"^{_re_escape(cache / "server.json")}(\\..*)?$"))')
    for rule in (optional or {}).values():
        lines.append(rule)
    return "\n".join(lines) + "\n"


def fence_gaps(ports: list[int] | None = None) -> list[str]:
    """Optional rules this Darwin's sandbox-exec does not accept (named gaps)."""
    return [name for name, rule in _optional_rules(ports or [DEFAULT_PORT]).items()
            if not _rule_supported(rule)]


def _supported_optional(ports: list[int]) -> dict[str, str]:
    return {name: rule for name, rule in _optional_rules(ports).items() if _rule_supported(rule)}


# ---------- status ----------

def effective_fence(settings: dict | None = None, provider: str = "claude") -> dict[str, Any]:
    """Containment status for `/api/ping`. `fenced` means applied *and* measured under the
    wrapper (MEASURED_UNDER_WRAPPER); applied but not measured reads `unmeasured`."""
    if not is_sandbox_enabled(settings):
        return {
            "status": STATUS_UNFENCED, "enabled": False, "mechanism": "none",
            "available": seatbelt_present(),  # cheap: nothing is run while the sandbox is off
        }

    prov = canonical_provider(provider)
    mech = resolve_mechanism(provider, settings)
    measured = mech == "seatbelt" and prov in MEASURED_UNDER_WRAPPER
    if mech == "seatbelt":
        if not is_seatbelt_available():
            reason = "sandbox-exec missing or unusable"
            return {"status": refused_status(reason), "enabled": True, "mechanism": "seatbelt",
                    "available": False, "reason": reason, "measured": False}
        return {
            "status": STATUS_FENCED if measured else STATUS_UNMEASURED,
            "enabled": True, "mechanism": "seatbelt", "available": True, "measured": measured,
            "gaps": fence_gaps(),
        }
    if mech == "claude_native":
        if prov != "claude":
            reason = f"claude_native unsupported for {provider}"
            return {"status": refused_status(reason), "enabled": True, "mechanism": "claude_native",
                    "available": False, "reason": reason, "measured": False}
        return {"status": STATUS_UNMEASURED, "enabled": True, "mechanism": "claude_native",
                "available": True, "measured": False}
    reason = f"unknown mechanism {mech}"
    return {"status": refused_status(reason), "enabled": True, "mechanism": mech,
            "available": False, "reason": reason, "measured": False}


# ---------- wrapping ----------

def wrap_argv(
    argv: list[str],
    root: str | Path,
    provider: str = "claude",
    settings: dict | None = None,
    *,
    spawn_cwd: str | Path | None = None,
) -> tuple[list[str], str]:
    """Wrap `argv` in the containment fence. Returns (argv, status):

    - `unfenced`: sandbox disabled; argv returned unchanged (a copy).
    - `wrapped`: containment applied.

    Containment that was requested and cannot be applied raises SandboxRefusalError;
    there is no status for a caller to forget to check.
    """
    if not is_sandbox_enabled(settings):
        return list(argv), STATUS_UNFENCED

    real_root = validate_root(root)
    mech = resolve_mechanism(provider, settings)

    if mech == "seatbelt":
        if not is_seatbelt_available():
            raise SandboxRefusalError("sandbox-exec missing or unusable")
        block = sandbox_block(settings)
        ports = live_server_ports()
        profile = build_seatbelt_profile(
            real_root, provider,
            extra_allowed=block.get("allow_paths"), extra_denied=block.get("deny_paths"),
            spawn_cwd=spawn_cwd, optional=_supported_optional(ports),
        )
        if argv and Path(argv[0]).name == "sandbox-exec":
            # Only our own profile for this root counts as already wrapped.
            if len(argv) > 3 and argv[0] == SANDBOX_EXEC and argv[1] == "-p" and argv[2] == profile:
                return list(argv), STATUS_WRAPPED
            raise SandboxRefusalError("argv already starts with sandbox-exec under another profile")
        return [SANDBOX_EXEC, "-p", profile, *argv], STATUS_WRAPPED

    if mech == "claude_native":
        if canonical_provider(provider) != "claude":
            raise SandboxRefusalError(f"claude_native unsupported for {provider}")
        if argv and Path(argv[0]).name == "sandbox-exec":
            raise SandboxRefusalError("claude_native cannot compose with an existing sandbox-exec argv")
        native = {"sandbox": {"enabled": True, "failIfUnavailable": True,
                              "allowUnsandboxedCommands": False}}
        wrapped = list(argv)
        if "--settings" in wrapped and wrapped.index("--settings") + 1 < len(wrapped):
            idx = wrapped.index("--settings")
            try:
                cur = json.loads(wrapped[idx + 1])
            except ValueError:
                cur = None
            if isinstance(cur, dict):
                cur.setdefault("sandbox", {}).update(native["sandbox"])
                wrapped[idx + 1] = json.dumps(cur)
            else:
                wrapped[idx + 1] = json.dumps(native)
        else:
            wrapped.extend(["--settings", json.dumps(native)])
        return wrapped, STATUS_WRAPPED

    raise SandboxRefusalError(f"unknown mechanism {mech}")


class FencedTurn(NamedTuple):
    argv: list[str]
    env: dict[str, str]
    status: str
    tmpdir: str | None


def scrub_env(env: dict[str, str], tmpdir: str | None = None) -> dict[str, str]:
    """Curator environment under the fence: no ssh-agent reach, no dyld injection, and
    TMPDIR pointing at the per-turn folder inside the root."""
    out = {k: v for k, v in env.items()
           if k not in ("SSH_AUTH_SOCK", "SSH_AGENT_PID") and not k.startswith("DYLD_")}
    if tmpdir:
        out["TMPDIR"] = tmpdir
    return out


def _turn_tmpdir(root: Path) -> str:
    """A fresh private folder under `<root>/.kettle/runtime/tmp/`; stale ones are pruned."""
    base = root / ".kettle" / "runtime" / "tmp"
    try:
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        # A curator can write inside `.kettle/`: a symlink planted at `runtime` or `tmp`
        # must not point this folder (or the prune below) anywhere outside the root.
        if not base.resolve().is_relative_to(root):
            raise SandboxRefusalError(f"per-turn TMPDIR {base} resolves outside the root")
        cutoff = time.time() - TMP_KEEP_SECONDS
        for old in base.iterdir():
            try:
                if (old.name.startswith("turn-") and old.is_dir() and not old.is_symlink()
                        and old.stat().st_mtime < cutoff):
                    shutil.rmtree(old, ignore_errors=True)
            except OSError:
                pass
        return tempfile.mkdtemp(prefix="turn-", dir=base)
    except OSError as exc:
        raise SandboxRefusalError(f"cannot create the per-turn TMPDIR under {base}: {exc}") from exc


def fence_turn(
    argv: list[str],
    root: str | Path,
    provider: str = "claude",
    settings: dict | None = None,
    *,
    env: dict[str, str] | None = None,
    spawn_cwd: str | Path | None = None,
) -> FencedTurn:
    """The one call a spawn site makes, AFTER `isolate_turn` (so Gemini's cwd and Codex's
    argv are final): returns the argv and env to hand to Popen. Raises SandboxRefusalError
    when containment is on and cannot be applied; the caller must not spawn then."""
    base_env = dict(os.environ if env is None else env)
    if not is_sandbox_enabled(settings):
        return FencedTurn(list(argv), base_env, STATUS_UNFENCED, None)
    real_root = validate_root(root)
    wrapped, status = wrap_argv(argv, real_root, provider, settings, spawn_cwd=spawn_cwd)
    tmpdir = _turn_tmpdir(real_root)
    return FencedTurn(wrapped, scrub_env(base_env, tmpdir), status, tmpdir)


def wrap_cmd(argv: list[str], root: str | Path | None = None, provider: str = "claude") -> list[str]:
    """Wrapped argv under an always-on sandbox (probes and tests). Raises on refusal."""
    wrapped, _ = wrap_argv(
        argv, root or Path.cwd(), provider, {"curator": {"sandbox": {"enabled": True}}},
    )
    return wrapped
