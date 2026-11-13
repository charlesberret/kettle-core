#!/usr/bin/env python3
"""Walk the legacy `.setsweep/` desk shapes a pre-Kettle install leaves behind.

Proves, on throwaway desks and a stub curator (no real provider):

  a. legacy-only desk — a project carried over in a legacy Setsweep registry
     with only `.setsweep/` on disk founds through the `desk_dir()` fallback
     without ever creating `.kettle/` (the supported upgrade path);
  b. split desk — a project with BOTH `.kettle/` and `.setsweep/` still serves
     its desk from `.kettle/` (desk_dir prefers it) while `kettle doctor`
     reports the split FAIL and `kettle migrate` refuses it, in dry-run and
     under --apply;
  c. `kettle migrate` — dry-run prints the plan and writes nothing; `--apply`
     renames `.setsweep/` → `.kettle/`, rewrites desk-internal absolute paths,
     and moves the legacy registry (plus its settings.json) to the Kettle
     paths — only once no split desks remain.

It also proves plain register adopts a `.setsweep`-only folder: the desk-dir
guard in `register_project` seeds the legacy desk in place — `.kettle/` is
never created, the pre-existing queue is not clobbered, and the registry
write still lands in the resolved (legacy) registry file.

Isolation: the server and every `kettle` CLI call run with their own HOME.
The project registry lives at the *legacy* Setsweep user path under that
HOME (no DESK_PROJECTS override) so `resolve_projects_path()` takes its
step-3 fallback — nothing touches the caller's real registry or settings.
The server binds an ephemeral port asserted to not be 4242.

    python3 tools/stranger_setsweep.py          # human log, STRANGER OK <step>
    python3 tools/stranger_setsweep.py --json   # one JSON object of step results

Exit 0 on success; exit 1 naming the failed step. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LIVE_PORT = 4242  # the live window's port — never bind or signal it
TOKEN_HEADER = "X-Kettle-Token"

# ---------------------------------------------------------------------------
# The stub curator. Spawned by the server exactly like a provider CLI —
# `stub -p <prompt> --output-format stream-json --verbose …` with cwd = the
# project root — so it answers in Claude stream-json and performs the writes a
# real curator would make. Unlike tools/stranger_sitting.py's stub it resolves
# the desk dir the way server.desk_dir() does: .kettle if present, else an
# existing .setsweep, else .kettle — so the same stub serves both desk shapes.
# ---------------------------------------------------------------------------
STUB = r"""#!@PYTHON@
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

argv = " ".join(sys.argv[1:])
root = Path.cwd()
# Mirror of server.desk_dir(): prefer .kettle, fall back to a .setsweep desk
# only when no .kettle exists.
desk = root / ".kettle" if (root / ".kettle").exists() else \
    (root / ".setsweep" if (root / ".setsweep").is_dir() else root / ".kettle")
rt = desk / "runtime"
qpath = rt / "queue.json"
today = date.today().isoformat()
proj = root.name
sid = "sid-stub"


def emit(d):
    print(json.dumps(d), flush=True)


def finish(text):
    emit({"type": "system", "subtype": "init", "session_id": sid,
          "model": "stub-curator"})
    emit({"type": "assistant",
          "message": {"content": [{"type": "text", "text": text}]}})
    emit({"type": "result", "usage": {"input_tokens": 1, "output_tokens": 1}})


def write_queue(entries, curated):
    rt.mkdir(parents=True, exist_ok=True)
    tmp = qpath.with_name("queue.json.tmp")
    tmp.write_text(json.dumps({"curated": curated, "entries": entries},
                              indent=2, ensure_ascii=False))
    os.replace(tmp, qpath)


def entry(eid, path, title, ask, brief, urgency="medium"):
    return {
        "id": eid, "title": title, "path": str(path),
        "project": proj, "project_root": str(root),
        "ask_type": "judgment", "ask": ask, "urgency": urgency,
        "status": "pending", "brief": brief,
    }


if "APPROVED the proposal" in argv or "Found the " in argv:
    sid = "sid-found"
    desk.mkdir(parents=True, exist_ok=True)
    (desk / "PROJECT.md").write_text(
        f"# {proj}\n\n## Your Words\n\n> review my drafts and flag what "
        "needs a second reader\n\n## What You Want From This Project\n\n"
        "Read drafts closely; flag anything unclear.\n")
    (desk / "MEMORY.md").write_text(f"# Memory — {proj}\n\n- founded {today}\n")
    (desk / "FAMILIARITY.md").write_text(
        f"# Familiarity — {proj}\n\n- alpha/beta/gamma drafts are the corpus\n")
    (desk / "SWEEP-ACTIONS.md").write_text("# Sweep Actions\n\n- none\n")
    (desk / "review-program.md").write_text(
        "# Review Program\n\n- batch 1: alpha.md, beta.md, gamma.md\n")
    write_queue([
        entry("e-alpha", root / "alpha.md", "Alpha — first",
              "Read and approve if it holds up", "First draft to review.",
              urgency="high"),
        entry("e-beta", root / "beta.md", "Beta — second",
              "Read and approve if it holds up", "Second draft to review."),
    ], today + " first batch")
    finish("Project notes are in place; alpha.md and beta.md are in your "
           "first batch.")
elif "write the proposal only" in argv or "the editable desk proposal" in argv:
    sid = "sid-propose"
    desk.mkdir(parents=True, exist_ok=True)
    (desk / "DESK-PROPOSAL.md").write_text(
        f"# Proposal — {proj}\n\n## What This Project Is\n\n"
        "Markdown drafts that want a second reader.\n\n"
        "## What You Want From It\n\nReview the drafts; flag what is unclear.\n\n"
        "## The First Files\n\n- alpha.md\n- beta.md\n\n"
        "## What I Won't Change\n\n- history, logs, and anything published\n")
    write_queue([{
        "id": "desk-proposal", "title": "Proposal",
        "path": str(desk / "DESK-PROPOSAL.md"),
        "project": proj, "project_root": str(root),
        "ask_type": "judgment",
        "ask": "Edit this until it matches what you want, then approve it",
        "urgency": "high", "status": "pending",
        "founding_phase": "proposal",
        "brief": "The plan for this desk and the first files it will show "
                 "you. Read The First Files before approving.",
    }], today + " founding proposal")
    finish("Proposal drafted — it is open on the left.")
else:
    sid = "sid-interview"
    finish("Drafts on disk — what do you want a second reader for?")
"""


class StepFail(Exception):
    def __init__(self, step: str, msg: str):
        super().__init__(msg)
        self.step = step


def _desk_for(root: Path) -> Path:
    """Mirror of server.desk_dir(): .kettle wins, .setsweep when alone, else .kettle."""
    k, s = root / ".kettle", root / ".setsweep"
    return k if k.exists() or not s.is_dir() else s


def _empty_queue(curated: str = "awaiting founding curation") -> str:
    return json.dumps({"curated": curated, "entries": []},
                      indent=2, ensure_ascii=False)


class Runner:
    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.proc: subprocess.Popen | None = None
        # Resolve at birth: macOS /var → /private/var, and probed registry
        # paths are compared against this root via .resolve().parents.
        self.tmp = Path(tempfile.mkdtemp(prefix="kettle-setsweep-stranger-")).resolve()
        self.home = self.tmp / "home"
        self.state = self.tmp / "state"
        self.base = ""
        self.token = ""
        self.port = 0
        self.version = ""
        self.server_log = self.tmp / "server.log"
        self._logfh = None
        # Registry locations under the temp HOME — probed from the real code so
        # the scenario works on macOS and XDG layouts alike. Filled in setup.
        self.user_registry: Path | None = None    # …/Kettle/projects.json
        self.legacy_registry: Path | None = None  # …/Setsweep/projects.json
        # Three temp projects:
        #   lega  — `.setsweep/` only, carried in the legacy registry (upgrade path)
        #   split — `.kettle/` AND `.setsweep/` both present (split desk)
        #   addc  — `.setsweep/` only on disk, registered via API mid-run
        self.roots: dict[str, Path] = {}
        self.pids: dict[str, str] = {}

    # ---------- helpers ----------
    def _note(self, step: str, detail: str = "") -> None:
        self.steps.append({"name": step, "ok": True, "detail": detail})

    def env(self) -> dict:
        """Subprocess env: isolated HOME, repo on PYTHONPATH, no DESK_PROJECTS —
        the point of the scenario is the real legacy-registry resolution."""
        env = dict(os.environ)
        env.pop("DESK_PROJECTS", None)
        env["HOME"] = str(self.home)
        env["PYTHONPATH"] = str(REPO) + os.pathsep + env.get("PYTHONPATH", "")
        return env

    def cli(self, *args: str, timeout: float = 30.0) -> tuple[int, str]:
        """Run the `kettle` entrypoint as installed: kettle.kettle_main:main."""
        proc = subprocess.run(
            [sys.executable, "-m", "kettle.kettle_main", *args],
            env=self.env(), cwd=str(REPO),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=timeout)
        return proc.returncode, proc.stdout

    def api(self, method: str, path: str, body: dict | None = None,
            timeout: float = 20.0) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header(TOKEN_HEADER, self.token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except json.JSONDecodeError:
                return e.code, {"error": f"unreadable {e.code} body"}

    def stream(self, path: str, body: dict, timeout: float = 45.0) -> list[dict]:
        """POST to an NDJSON route; return events. Fails on refusal or error."""
        req = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode(), method="POST")
        req.add_header(TOKEN_HEADER, self.token)
        req.add_header("Content-Type", "application/json")
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            raw = e.read() or b"{}"
            try:
                j = json.loads(raw)
            except json.JSONDecodeError:
                j = {"error": raw[:200].decode("utf-8", "replace")}
            raise StepFail("", f"{path} refused {e.code}: {j.get('error', j)}")
        events: list[dict] = []
        with resp:
            for raw in resp:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    events.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
        return events

    def expect_stream(self, step: str, path: str, body: dict) -> list[dict]:
        try:
            events = self.stream(path, body)
        except StepFail as e:
            e.step = step
            raise
        errors = [e.get("s") for e in events if e.get("t") == "error"]
        done = [e for e in events if e.get("t") == "done"]
        if errors:
            raise StepFail(step, f"{path} stream error: {errors[0]}")
        if not done:
            raise StepFail(step, f"{path} stream ended without done")
        if done[-1].get("error"):
            raise StepFail(step, f"{path} done.error: {done[-1]['error']}")
        return events

    def _mkproject(self, key: str, name: str, drafts: list[str]) -> Path:
        root = self.home / f"proj-{key}"
        root.mkdir(parents=True)
        for f in drafts:
            (root / f).write_text(f"# {f}\n\nDraft {f}: a file for a second reader.\n")
        git_env = dict(os.environ)
        git_env["GIT_TEMPLATE_DIR"] = str(self.state / "git-template")

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", str(root), *args], check=True,
                           env=git_env, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)

        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=stranger", "-c",
            "user.email=stranger@localhost", "commit", "-qm", "init")
        self.roots[key] = root
        return root

    # ---------- the walk ----------
    def setup(self) -> None:
        step = "setup"
        if shutil.which("git") is None:
            raise StepFail(step, "git not on PATH — cannot make the temp project")
        (self.home / ".cache" / "kettle").mkdir(parents=True)
        self.state.mkdir(parents=True)
        (self.state / "git-template").mkdir()

        # Registry locations from the real path functions, under the temp HOME.
        rc, out = self.cli_probe_paths()
        if rc != 0:
            raise StepFail(step, f"registry path probe failed: {out[-300:]}")
        try:
            paths = json.loads(out.strip().splitlines()[-1])
        except json.JSONDecodeError:
            raise StepFail(step, f"registry path probe unreadable: {out[-300:]}")
        self.user_registry = Path(paths["user"])
        self.legacy_registry = Path(paths["legacy"])
        if self.user_registry == self.legacy_registry:
            raise StepFail(step, "user and legacy registry paths collide")
        for p in (self.user_registry, self.legacy_registry):
            if self.home not in p.resolve().parents:
                raise StepFail(step, f"registry path {p} escapes temp HOME")

        # lega: a pre-Kettle desk — `.setsweep/` + seeded queue, carried in the
        # legacy registry with a legacy-absolute `ledger` field (exercises the
        # migrate path-rewrite for registry fields).
        lega = self._mkproject("lega", "lega", ["alpha.md", "beta.md", "gamma.md"])
        (lega / ".setsweep" / "runtime").mkdir(parents=True)
        (lega / ".setsweep" / "runtime" / "queue.json").write_text(_empty_queue())

        # split: both desks, each with a marker queue so we can tell which one
        # the server actually reads.
        split = self._mkproject("split", "split", ["alpha.md"])
        for dname, marker in ((".kettle", "e-kettle-marker"),
                              (".setsweep", "e-setsweep-marker")):
            qdir = split / dname / "runtime"
            qdir.mkdir(parents=True)
            qdir.joinpath("queue.json").write_text(json.dumps({
                "curated": f"seeded {dname} queue",
                "entries": [{
                    "id": marker, "title": f"{dname} marker",
                    "path": str(split / "alpha.md"),
                    "project": "split", "project_root": str(split),
                    "ask_type": "judgment", "ask": "which desk did this come from",
                    "urgency": "medium", "status": "pending",
                    "brief": f"Marker entry seeded under {dname}.",
                }],
            }, indent=2))

        # addc: `.setsweep/` only on disk, NOT in the registry — registered
        # through the real API in the register-adopts step. Its queue carries a
        # marker entry so we can prove register does not clobber it.
        addc = self._mkproject("addc", "addc", ["alpha.md"])
        (addc / ".setsweep" / "runtime").mkdir(parents=True)
        (addc / ".setsweep" / "runtime" / "queue.json").write_text(json.dumps({
            "curated": "addc legacy queue",
            "entries": [{
                "id": "e-addc-legacy", "title": "addc legacy marker",
                "path": str(addc / "alpha.md"),
                "project": "addc", "project_root": str(addc),
                "ask_type": "judgment", "ask": "pre-Kettle leftover",
                "urgency": "medium", "status": "pending",
                "brief": "Marker entry seeded under .setsweep before register.",
            }],
        }, indent=2))

        stub = self.state / "curator-stub"
        stub.write_text(STUB.replace("@PYTHON@", sys.executable))
        stub.chmod(0o755)

        self.legacy_registry.parent.mkdir(parents=True, exist_ok=True)
        self.legacy_registry.write_text(json.dumps({"projects": [
            {"id": "lega", "name": "lega", "root": str(lega),
             "ledger": str(lega / ".setsweep" / "sweep-ledger.jsonl")},
            {"id": "split", "name": "split", "root": str(split)},
        ]}, indent=2))
        self.pids = {"lega": "lega", "split": "split"}
        # Settings live beside the resolved registry (SETTINGS_PATH = parent).
        self.legacy_registry.parent.joinpath("settings.json").write_text(
            json.dumps({
                "curator": {"provider": "claude", "command": str(stub)},
                "sweepVerbosity": "quiet",
            }, indent=2))
        self._note(step, f"tmp={self.tmp} legacy_registry={self.legacy_registry}")

    def cli_probe_paths(self) -> tuple[int, str]:
        code = ("import json; from kettle import server; "
                "print(json.dumps({'user': str(server.user_projects_path()), "
                "'legacy': str(server.legacy_user_projects_path())}))")
        proc = subprocess.run([sys.executable, "-c", code], env=self.env(),
                              cwd=str(REPO), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=20)
        return proc.returncode, proc.stdout

    def bind(self) -> None:
        step = "bind"
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        if self.port == LIVE_PORT:
            raise StepFail(step, "ephemeral bind landed on 4242 — refusing")
        self._logfh = open(self.server_log, "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "kettle.server",
             "--port", str(self.port), "--no-open"],
            stdout=subprocess.DEVNULL, stderr=self._logfh,
            env=self.env(), cwd=str(REPO))
        self.base = f"http://127.0.0.1:{self.port}"
        discovery = self.home / ".cache" / "kettle" / "server.json"
        deadline = time.monotonic() + 15
        last = "discovery file never appeared"
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                tail = self.server_log.read_text(errors="replace")[-800:]
                raise StepFail(
                    step, f"server exited rc={self.proc.returncode}: {tail}")
            try:
                if discovery.is_file():
                    self.token = json.loads(
                        discovery.read_text()).get("token") or ""
                if not self.token:
                    raise RuntimeError("no token yet")
                s, j = self.api("GET", "/api/ping", timeout=2)
                if s == 200 and j.get("app") == "kettle":
                    self.version = str(j.get("version") or "")
                    self._note(step, f"port={self.port} ping ok")
                    return
                last = f"ping {s}: {j.get('error') or j.get('app')}"
            except Exception as e:  # noqa: BLE001
                last = str(e)
            time.sleep(0.2)
        raise StepFail(step, f"server never became ready: {last}")

    def registry_fallback(self) -> None:
        """The server resolved the legacy Setsweep registry in place: it serves
        the projects only that file holds, and no parallel Kettle registry was
        created (resolve_projects_path step 3 — read/write in place)."""
        step = "registry-fallback"
        s, j = self.api("GET", "/api/projects")
        ids = {p.get("id") for p in (j.get("projects") or [])} if s == 200 else set()
        if s != 200 or ids != {"lega", "split"}:
            raise StepFail(step, f"/api/projects {s}: ids={ids} want lega+split "
                                 f"(legacy registry not resolved in place?)")
        if self.user_registry.exists():
            raise StepFail(step, "a parallel Kettle registry was created — "
                                 "legacy path not used in place")
        self._note(step, "server reads …/Setsweep/projects.json in place")

    def legacy_found(self) -> None:
        """Found the `.setsweep`-only desk end to end: interview, proposal,
        approval, Found — every file must land under `.setsweep/` and `.kettle/`
        must never be created."""
        step = "legacy-found"
        lega = self.roots["lega"]
        pid = self.pids["lega"]
        self.expect_stream(step, "/api/interview",
                           {"project": pid, "message": ""})
        self.expect_stream(step, "/api/propose", {"project": pid})
        if not (lega / ".setsweep" / "DESK-PROPOSAL.md").is_file():
            raise StepFail(step, "proposal did not land under .setsweep/")
        s, j = self.api("POST", "/api/approve",
                        {"project": pid, "id": "desk-proposal"})
        if s != 200 or j.get("founding") is not True:
            raise StepFail(step, f"proposal approve {s}: {j}")
        self.expect_stream(step, "/api/found", {"project": pid})
        s, j = self.api("GET", f"/api/interview?project={pid}")
        if s != 200 or j.get("founded") is not True \
                or j.get("status") != "founded":
            raise StepFail(step, f"desk not founded after /api/found: {s} {j}")
        if not (lega / ".setsweep" / "PROJECT.md").is_file():
            raise StepFail(step, "charter missing under .setsweep/")
        sess = lega / ".setsweep" / "runtime" / "session.json"
        if not sess.is_file() or json.loads(sess.read_text()).get("status") \
                != "founded":
            raise StepFail(step, "session.json under .setsweep not 'founded'")
        if (lega / ".kettle").exists():
            raise StepFail(step, ".kettle/ was created for a legacy-only desk")
        self._note(step, "found via .setsweep/ fallback; .kettle never created")

    def register_adopts(self) -> None:
        """Register a `.setsweep`-only folder through the real API. The desk-dir
        guard in register_project (server.py) adopts the legacy desk in place:
        `.kettle/` is never created, the seeded queue is not clobbered, and the
        registry write still lands in the resolved legacy file."""
        step = "register-adopts"
        addc = self.roots["addc"]
        s, j = self.api("POST", "/api/projects/add", {
            "name": "addc", "root": str(addc),
            "note": "These are my drafts — flag anything needing a second reader."})
        if s != 200 or not j.get("ok"):
            raise StepFail(step, f"projects/add {s}: {j.get('error', j)}")
        pid = j.get("id") or (j.get("project") or {}).get("id")
        if not pid:
            raise StepFail(step, f"no project id in response: {j}")
        self.pids["addc"] = pid
        if (addc / ".kettle").exists():
            raise StepFail(step, "register created .kettle/ beside .setsweep/ "
                                 "— split writable state (guard regressed)")
        qpath = addc / ".setsweep" / "runtime" / "queue.json"
        if not qpath.is_file():
            raise StepFail(step, "legacy queue missing after register")
        try:
            ids = {e.get("id") for e in
                   json.loads(qpath.read_text()).get("entries", [])}
        except json.JSONDecodeError as e:
            raise StepFail(step, f"legacy queue unreadable after register: {e}")
        if "e-addc-legacy" not in ids:
            raise StepFail(step, "register clobbered the legacy queue")
        if not (addc / ".setsweep" / "runtime" / "session.json").is_file():
            raise StepFail(step, "founding note not seeded under .setsweep/")
        if not (addc / ".setsweep" / "outbound" / "README.md").is_file():
            raise StepFail(step, "egress README not seeded under .setsweep/")
        # The registry write itself went to the legacy file in place — no
        # parallel Kettle registry appeared.
        if self.user_registry.exists():
            raise StepFail(step, "register created a parallel Kettle registry")
        try:
            ids = {p.get("id") for p in json.loads(
                self.legacy_registry.read_text()).get("projects", [])}
        except (OSError, json.JSONDecodeError) as e:
            raise StepFail(step, f"legacy registry unreadable after add: {e}")
        if pid not in ids:
            raise StepFail(step, "registered project missing from legacy registry")
        self._note(step, f"{pid}: .setsweep/ desk adopted in place; "
                         "no .kettle/ created")

    def split_prefers_kettle(self) -> None:
        """With both desks present the server silently serves `.kettle/` — the
        split surface is doctor + migrate, not the desk layer."""
        step = "split-prefers-kettle"
        s, j = self.api("GET",
                        f"/api/queue?project={self.pids['split']}&mutate=0")
        if s != 200:
            raise StepFail(step, f"GET /api/queue {s}: {j.get('error')}")
        ids = {e.get("id") for e in (j.get("entries") or [])}
        if "e-kettle-marker" not in ids or "e-setsweep-marker" in ids:
            raise StepFail(step, f"queue read {ids} — .kettle did not win")
        self._note(step, "desk_dir prefers .kettle/; .setsweep queue unread")

    def doctor_split(self) -> None:
        step = "doctor-split"
        rc, out = self.cli("doctor")
        if rc != 1:
            raise StepFail(step, f"kettle doctor rc={rc} (want 1)\n{out}")
        if "split risk" not in out or "split" not in out:
            raise StepFail(step, f"doctor did not name the split desk\n{out}")
        self._note(step, "doctor FAILs the split desk (exit 1)")

    def migrate_dry(self) -> None:
        step = "migrate-dry"
        lega, split, addc = (self.roots[k] for k in ("lega", "split", "addc"))
        rc, out = self.cli("migrate")
        if rc != 1:
            raise StepFail(step, f"kettle migrate rc={rc} (want 1: refusals)\n{out}")
        for want in ("dry-run", "rename", "REFUSE", "split desk"):
            if want not in out:
                raise StepFail(step, f"dry-run output missing {want!r}\n{out}")
        for root in (lega, addc):
            if str(root / ".kettle") not in out:
                raise StepFail(step, f"dry-run misses a rename for {root}\n{out}")
        if "rewrite  ledger" not in out:
            raise StepFail(step, f"no ledger path-rewrite planned\n{out}")
        # Writes nothing.
        for root in (lega, addc):
            if (root / ".kettle").exists() or not (root / ".setsweep").is_dir():
                raise StepFail(step, f"dry-run touched {root} desk dirs")
        if not (split / ".setsweep").is_dir():
            raise StepFail(step, "dry-run touched the split desk")
        if self.user_registry.exists():
            raise StepFail(step, "dry-run moved the registry")
        self._note(step, "plan printed (2 renames + refuse + registry move + "
                         "ledger rewrite); nothing written")

    def migrate_blocked(self) -> None:
        step = "migrate-blocked"
        lega, split, addc = (self.roots[k] for k in ("lega", "split", "addc"))
        rc, out = self.cli("migrate", "--apply")
        if rc != 1 or "refusals present" not in out:
            raise StepFail(step, f"migrate --apply rc={rc} (want blocked)\n{out}")
        for root in (lega, addc):
            if (root / ".kettle").exists() or not (root / ".setsweep").is_dir():
                raise StepFail(step, "--apply wrote despite refusals")
        if not (split / ".setsweep").is_dir() or self.user_registry.exists():
            raise StepFail(step, "--apply wrote despite refusals")
        self._note(step, "--apply refused the whole plan; nothing written")

    def migrate_apply(self) -> None:
        step = "migrate-apply"
        lega, addc = self.roots["lega"], self.roots["addc"]
        # The instructed manual resolution of the remaining split desk.
        shutil.rmtree(self.roots["split"] / ".setsweep")

        rc, out = self.cli("doctor")
        if rc != 0 or "legacy .setsweep/ desk(s) in use" not in out:
            raise StepFail(step, f"post-resolve doctor rc={rc} (want hint)\n{out}")
        rc, out = self.cli("migrate")
        if rc != 0 or "dry-run" not in out:
            raise StepFail(step, f"clean dry-run rc={rc}\n{out}")
        if (lega / ".kettle").exists() or (addc / ".kettle").exists():
            raise StepFail(step, "clean dry-run wrote anyway")
        rc, out = self.cli("migrate", "--apply")
        if rc != 0 or "migrate: applied" not in out:
            raise StepFail(step, f"migrate --apply rc={rc}\n{out}")
        for root in (lega, addc):
            if (root / ".setsweep").exists() or not (root / ".kettle").is_dir():
                raise StepFail(step, f".setsweep/ not renamed at {root}")
        if not (lega / ".kettle" / "PROJECT.md").is_file() \
                or not (lega / ".kettle" / "runtime" / "queue.json").is_file():
            raise StepFail(step, "renamed desk is incomplete")
        aq = json.loads(
            (addc / ".kettle" / "runtime" / "queue.json").read_text())
        if "e-addc-legacy" not in {e.get("id") for e in aq.get("entries", [])}:
            raise StepFail(step, "addc marker queue entry lost in the rename")
        if not self.user_registry.is_file():
            raise StepFail(step, "registry not moved to the Kettle path")
        if self.legacy_registry.exists():
            raise StepFail(step, "legacy registry left behind")
        if not self.user_registry.parent.joinpath("settings.json").is_file():
            raise StepFail(step, "settings.json not moved with the registry")
        try:
            reg = json.loads(self.user_registry.read_text())
        except (OSError, json.JSONDecodeError) as e:
            raise StepFail(step, f"moved registry unreadable: {e}")
        by_id = {p.get("id"): p for p in reg.get("projects", [])
                 if isinstance(p, dict)}
        want_ledger = str(lega / ".kettle" / "sweep-ledger.jsonl")
        if by_id.get("lega", {}).get("ledger") != want_ledger:
            raise StepFail(step, "registry ledger field not rewritten "
                                 f"(got {by_id.get('lega', {}).get('ledger')!r})")
        if self.pids.get("addc") not in by_id:
            raise StepFail(step, "registry move lost the project added mid-run")
        self._note(step, "2 desks renamed, ledger rewrite, and "
                         "registry+settings move all applied")

    def close(self) -> None:
        step = "close"
        leftovers = [str(p) for p in self.home.rglob(".setsweep")]
        if leftovers:
            raise StepFail(step, f".setsweep dirs left behind: {leftovers}")
        for key in ("lega", "split", "addc"):
            if not (self.roots[key] / ".kettle").is_dir():
                raise StepFail(step, f"{key} has no .kettle/ desk at close")
        self._note(step, "one writable desk per project; no .setsweep anywhere")

    def teardown(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
            self.proc = None
        if self._logfh is not None:
            self._logfh.close()
            self._logfh = None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true",
                    help="print one JSON object of step results")
    ap.add_argument("--keep", action="store_true",
                    help="keep the temp tree on success too (for inspection)")
    args = ap.parse_args()

    r = Runner()
    t0 = time.monotonic()
    failed: StepFail | None = None

    def _die(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, _die)
    signal.signal(signal.SIGINT, _die)

    def say(msg: str) -> None:
        print(msg, file=sys.stderr if args.json else sys.stdout, flush=True)

    try:
        for fn in (r.setup, r.bind, r.registry_fallback, r.legacy_found,
                   r.register_adopts, r.split_prefers_kettle, r.doctor_split,
                   r.migrate_dry, r.migrate_blocked, r.migrate_apply, r.close):
            fn()
            say(f"STRANGER OK {r.steps[-1]['name']}"
                + (f" — {r.steps[-1]['detail']}" if r.steps[-1]["detail"] else ""))
    except StepFail as e:
        failed = e
    finally:
        r.teardown()

    duration = round(time.monotonic() - t0, 2)
    ok = failed is None
    result = {
        "ok": ok,
        "version": r.version,
        "port": r.port,
        "projects": r.pids,
        "duration_s": duration,
        "steps": r.steps,
    }
    if not ok:
        result["failed"] = failed.step or "unknown"
        result["error"] = str(failed)
        say(f"STRANGER FAIL {result['failed']}: {result['error']}")
        say(f"kept temp tree for inspection: {r.tmp}")

    if args.json:
        print(json.dumps(result, indent=2))

    if ok and not args.keep:
        shutil.rmtree(r.tmp, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
