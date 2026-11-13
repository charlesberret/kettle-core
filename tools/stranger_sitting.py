#!/usr/bin/env python3
"""Walk one complete stranger sitting against a stub curator — no real provider.

Proves the core flow end to end on a throwaway desk: register a temp git
project, run the founding interview + proposal + found, approve and comment on
a queued entry, sweep the batch, and close — then tears the server down.

Isolation: the server runs with its own HOME, its own `DESK_PROJECTS` registry
and settings file (which points `curator.command` at the stub), on an
ephemeral port that is asserted to not be 4242. Nothing touches the caller's
real registry, settings, or the live window.

    python3 tools/stranger_sitting.py          # human log, STRANGER OK <step>
    python3 tools/stranger_sitting.py --json   # one JSON object of step results

Exit 0 on success; exit 1 naming the failed step. Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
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
# real curator would make through its tools: the proposal, the charter + first
# queue, and the sweep close (archive + round notes + restock).
# ---------------------------------------------------------------------------
STUB = r"""#!@PYTHON@
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

argv = " ".join(sys.argv[1:])
root = Path.cwd()
desk = root / ".kettle"
rt = desk / "runtime"
qpath = rt / "queue.json"
stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
today = date.today().isoformat()
proj = root.name
sid = "sid-stub"
line = "stub turn"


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


def unique(path):
    n = 2
    p = path
    while p.exists():
        p = path.with_name(path.stem + f"-{n}" + path.suffix)
        n += 1
    return p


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
        entry("e-gamma", root / "gamma.md", "Gamma — third",
              "Read and approve if it holds up", "Third draft to review."),
    ], today + " first batch")
    finish("Project notes are in place; alpha.md, beta.md and gamma.md are "
           "in your first batch.")
elif "CLOSE already ran mechanically" in argv:
    sid = "sid-accrue"
    write_queue([
        entry("e-gamma", root / "gamma.md", "Gamma — next batch",
              "Read and approve if it holds up", "Next batch after a quiet close."),
    ], today + " restock")
    finish("Restocked the queue with the next batch.")
elif "write the proposal only" in argv or "the editable desk proposal" in argv:
    sid = "sid-propose"
    desk.mkdir(parents=True, exist_ok=True)
    (desk / "DESK-PROPOSAL.md").write_text(
        f"# Proposal — {proj}\n\n## What This Project Is\n\n"
        "Three markdown drafts that want a second reader.\n\n"
        "## What You Want From It\n\nReview the drafts; flag what is unclear.\n\n"
        "## The First Files\n\n- alpha.md\n- beta.md\n- gamma.md\n\n"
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
elif "the sweep is the iteration" in argv or "Review and sweep" in argv:
    sid = "sid-sweep"
    entries = []
    if qpath.exists():
        try:
            entries = (json.loads(qpath.read_text()) or {}).get("entries") or []
        except json.JSONDecodeError:
            entries = []
    if entries:
        adir = desk / "archive"
        adir.mkdir(parents=True, exist_ok=True)
        apath = unique(adir / f"{stamp}-batch.json")
        apath.write_text(json.dumps(
            {"archived": today, "project": proj, "entries": entries}, indent=2))
        for e in entries:
            snap = rt / "snapshots" / (str(e.get("id")) + ".orig")
            try:
                snap.unlink()
            except OSError:
                pass
    rdir = desk / "rounds"
    rdir.mkdir(parents=True, exist_ok=True)
    rpath = unique(rdir / f"{stamp}.md")
    rpath.write_text(
        f"# Round Notes — {today}\n\n## What I Did\n\n"
        "- applied the approvals and your note; archived the batch\n\n"
        "## What I Now Think You Want\n\nNothing changed.\n\n"
        "## What's Next\n\n- gamma.md\n")
    write_queue([
        entry(f"round-{stamp}", rpath, "Round Notes",
              "Check that I've understood what you want",
              "Closed the batch and filed round notes.", urgency="high"),
        entry("e-gamma", root / "gamma.md", "Gamma — next batch",
              "Read and approve if it holds up", "Next batch after the close."),
    ], today + " swept")
    finish("Closed the batch, applied your rulings, filed round notes.")
else:
    sid = "sid-interview"
    finish("Three drafts on disk — what do you want a second reader for?")
"""


class StepFail(Exception):
    def __init__(self, step: str, msg: str):
        super().__init__(msg)
        self.step = step


class Runner:
    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.proc: subprocess.Popen | None = None
        self.tmp = Path(tempfile.mkdtemp(prefix="kettle-stranger-"))
        self.home = self.tmp / "home"
        self.state = self.tmp / "state"
        self.root = self.home / "proj"
        self.base = ""
        self.token = ""
        self.port = 0
        self.pid = ""
        self.target = ""
        self.version = ""
        self.server_log = self.tmp / "server.log"
        self._logfh = None

    # ---------- helpers ----------
    def _note(self, step: str, detail: str = "") -> None:
        self.steps.append({"name": step, "ok": True, "detail": detail})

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

    def tree_hash(self) -> str:
        """Every project file except the .kettle/ desk apparatus — the user's tree."""
        h = hashlib.sha256()
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if rel.parts[0] == ".kettle":
                continue
            if p.is_symlink() or not p.is_file():
                continue
            h.update(str(rel).encode() + b"\0")
            h.update(p.read_bytes())
        return h.hexdigest()

    def desk(self) -> Path:
        return self.root / ".kettle"

    def queue_entries(self, step: str) -> list[dict]:
        s, j = self.api("GET", f"/api/queue?project={self.pid}&mutate=0")
        if s != 200:
            raise StepFail(step, f"GET /api/queue {s}: {j.get('error')}")
        return j.get("entries") or []

    # ---------- the walk ----------
    def setup(self) -> None:
        step = "setup"
        if shutil.which("git") is None:
            raise StepFail(step, "git not on PATH — cannot make the temp project")
        (self.home / ".cache" / "kettle").mkdir(parents=True)
        self.state.mkdir(parents=True)
        self.root.mkdir(parents=True)
        for name in ("alpha.md", "beta.md", "gamma.md"):
            (self.root / name).write_text(
                f"# {name}\n\nDraft {name}: a file for a second reader.\n")
        git_env = dict(os.environ)
        # An empty template dir: a global init.templateDir must not hook a
        # throwaway repo (same reasoning as tests/conftest.py).
        git_env["GIT_TEMPLATE_DIR"] = str(self.state / "git-template")
        (self.state / "git-template").mkdir()

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", str(self.root), *args], check=True,
                           env=git_env, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)

        try:
            git("init", "-q")
            git("add", "-A")
            git("-c", "user.name=stranger", "-c",
                "user.email=stranger@localhost", "commit", "-qm", "init")
        except subprocess.CalledProcessError as e:
            raise StepFail(step, f"git failed: {e}")

        stub = self.state / "curator-stub"
        stub.write_text(STUB.replace("@PYTHON@", sys.executable))
        stub.chmod(0o755)
        (self.state / "projects.json").write_text('{"projects": []}\n')
        (self.state / "settings.json").write_text(json.dumps({
            "curator": {"provider": "claude", "command": str(stub)},
            "sweepVerbosity": "quiet",
        }, indent=2))
        self._note(step, f"tmp={self.tmp}")

    def bind(self) -> None:
        step = "bind"
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        if self.port == LIVE_PORT:
            raise StepFail(step, "ephemeral bind landed on 4242 — refusing")
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["DESK_PROJECTS"] = str(self.state / "projects.json")
        env["PYTHONPATH"] = str(REPO) + os.pathsep + env.get("PYTHONPATH", "")
        self._logfh = open(self.server_log, "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "kettle.server",
             "--port", str(self.port), "--no-open"],
            stdout=subprocess.DEVNULL, stderr=self._logfh,
            env=env, cwd=str(REPO))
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

    def register(self) -> None:
        step = "register"
        s, j = self.api("POST", "/api/projects/add", {
            "name": "stranger", "root": str(self.root),
            "note": "These are my drafts — read them and flag anything that "
                    "needs a second reader."})
        if s != 200 or not j.get("ok"):
            raise StepFail(step, f"projects/add {s}: {j.get('error', j)}")
        self.pid = j.get("id") or (j.get("project") or {}).get("id")
        if not self.pid:
            raise StepFail(step, f"no project id in response: {j}")
        if not self.desk().is_dir():
            raise StepFail(step, "register did not create .kettle/")
        s2, j2 = self.api("GET", "/api/projects")
        if s2 != 200 or not any(p.get("id") == self.pid
                                for p in j2.get("projects", [])):
            raise StepFail(step, "registered project absent from /api/projects")
        self._note(step, f"project={self.pid}")

    def interview(self) -> None:
        step = "interview"
        self.expect_stream(step, "/api/interview",
                           {"project": self.pid, "message": ""})
        s, j = self.api("GET", f"/api/interview?project={self.pid}")
        if s != 200 or j.get("status") != "interviewing":
            raise StepFail(step, f"interview status: {s} {j}")
        self._note(step)

    def propose(self) -> None:
        step = "propose"
        self.expect_stream(step, "/api/propose", {"project": self.pid})
        if not (self.desk() / "DESK-PROPOSAL.md").is_file():
            raise StepFail(step, "no DESK-PROPOSAL.md after propose")
        s, j = self.api("GET", f"/api/interview?project={self.pid}")
        if s != 200 or j.get("status") != "proposing" or not j.get("has_proposal"):
            raise StepFail(step, f"interview not proposing: {s} {j}")
        self._note(step)

    def found(self) -> None:
        step = "found"
        s, j = self.api("POST", "/api/approve",
                        {"project": self.pid, "id": "desk-proposal"})
        if s != 200 or j.get("founding") is not True:
            raise StepFail(step, f"proposal approve {s}: {j}")
        self.expect_stream(step, "/api/found", {"project": self.pid})
        s, j = self.api("GET", f"/api/interview?project={self.pid}")
        if s != 200 or j.get("founded") is not True \
                or j.get("status") != "founded":
            raise StepFail(step, f"desk not founded after /api/found: {s} {j}")
        if not (self.desk() / "PROJECT.md").is_file():
            raise StepFail(step, "no PROJECT.md charter after found")
        content = [e for e in self.queue_entries(step)
                   if e.get("id") != "desk-proposal"]
        if not content:
            raise StepFail(step, "found filed no content entries")
        self._note(step, f"{len(content)} content entries")

    def approve(self) -> None:
        step = "approve"
        before = self.tree_hash()
        candidates = [e for e in self.queue_entries(step)
                      if e.get("id") != "desk-proposal"
                      and e.get("status") == "pending"]
        if not candidates:
            raise StepFail(step, "no pending content entry to approve")
        target = candidates[0]["id"]
        s, j = self.api("POST", "/api/approve",
                        {"project": self.pid, "id": target})
        if s != 200 or not j.get("ok"):
            raise StepFail(step, f"approve {s}: {j}")
        if j.get("founding"):
            raise StepFail(step, "content approve unexpectedly read as founding")
        after = self.tree_hash()
        if after != before:
            raise StepFail(step, "approve changed the project tree")
        outbound = self.desk() / "outbound"
        staged = [p for p in outbound.glob("*.md") if p.name != "README.md"] \
            if outbound.is_dir() else []
        if staged:
            raise StepFail(step, f"approve staged egress: {[p.name for p in staged]}")
        self.target = target
        self._note(step, f"{target} bookmarked; tree hash unchanged; egress empty")

    def comment(self) -> None:
        step = "comment"
        s, j = self.api("POST", "/api/comment", {
            "project": self.pid, "id": self.target,
            "text": "second pass — please re-check the middle section"})
        if s != 200 or not j.get("ok"):
            raise StepFail(step, f"comment {s}: {j}")
        entry = next((e for e in self.queue_entries(step)
                      if e.get("id") == self.target), {})
        note = entry.get("comment") or ""
        hist = entry.get("comment_history") or []
        if note != "second pass — please re-check the middle section" \
                and not any("middle section" in str(h) for h in hist):
            raise StepFail(step, f"comment did not land on {self.target}")
        self._note(step)

    def sweep(self) -> None:
        step = "sweep"
        self.expect_stream(step, "/api/sweep", {"project": self.pid})
        archive = self.desk() / "archive"
        batches = sorted(archive.glob("*-batch.json")) if archive.is_dir() else []
        archived_ids: set[str] = set()
        for b in batches:
            try:
                archived_ids.update(
                    str(e.get("id")) for e in
                    (json.loads(b.read_text()).get("entries") or []))
            except json.JSONDecodeError:
                pass
        if self.target not in archived_ids:
            raise StepFail(
                step, f"{self.target} not in any archive batch ({batches})")
        live_ids = {e.get("id") for e in self.queue_entries(step)}
        if self.target in live_ids:
            raise StepFail(step, f"{self.target} still live after sweep")
        clog = self.desk() / "runtime" / "comments.log"
        closed = clog.is_file() and "[kettle:closed through" in clog.read_text()
        if not closed:
            raise StepFail(step, "sweep did not retire the consumed comment")
        health = self.desk() / "runtime" / "sweep-health.json"
        state = ""
        if health.is_file():
            try:
                state = json.loads(health.read_text()).get("state", "")
            except json.JSONDecodeError:
                pass
        if state != "done":
            raise StepFail(step, f"sweep-health state={state!r}, want 'done'")
        self._note(step, f"{self.target} archived; comment consumed")

    def close(self) -> None:
        step = "close"
        s, j = self.api("GET", f"/api/interview?project={self.pid}")
        if s != 200 or j.get("founded") is not True \
                or j.get("status") != "founded":
            raise StepFail(step, f"desk not founded at close: {s} {j}")
        if (self.root / ".setsweep").exists():
            raise StepFail(step, ".setsweep/ desk was written — split state")
        self._note(step, "desk reads founded; .kettle only")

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
        for fn in (r.setup, r.bind, r.register, r.interview, r.propose,
                   r.found, r.approve, r.comment, r.sweep, r.close):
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
        "project": r.pid,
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
