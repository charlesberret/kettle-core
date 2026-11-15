#!/usr/bin/env python3
"""Literal INSTALL.md walkthrough for a stranger, scripted.

Walks the "To use Kettle" table end to end in a throwaway environment:
a fake HOME (fresh user registry), a curated `bin/` on PATH holding only
the venv's console scripts plus `git`/`python3` (so a bare `kettle` can
never exec the real `kettle-tui` and spawn a sidecar), a stub
`curator.command` for the founding interview, and an explicit
non-4242 port for the web boot (4242 is the live window's port).

Steps mirror INSTALL.md: venv + editable install → `kettle --version` →
`kettle doctor` → `kettle projects` → `kettle add --note` → `kettle found`
→ `kettle-web --port` + `GET /` + `GET /api/ping` with the discovery
token → SIGTERM teardown → discovery record gone.

Exit 0 when every step passes; each line prints STRANGER OK/STRANGER FAIL.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

LIVE_PORT = 4242           # the live window's port — never bind or probe it
REPO = Path(__file__).resolve().parent.parent
TOKEN_HEADER = "X-Kettle-Token"

STUB = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
argv = " ".join(sys.argv[1:])
if "founding agent" in argv or "Found the " in argv:
    desk = Path(os.environ["STUB_DESK"]); desk.mkdir(parents=True, exist_ok=True)
    (desk / "PROJECT.md").write_text("# stub project\\n")
    (desk / "MEMORY.md").write_text("# Memory\\n")
    (desk / "FAMILIARITY.md").write_text("# Familiarity\\n")
    (desk / "SWEEP-ACTIONS.md").write_text("# Sweep Actions\\n- none\\n")
    (desk / "review-program.md").write_text("# Review Program\\n- batch 1\\n")
    rt = desk / "runtime"; rt.mkdir(exist_ok=True)
    (rt / "queue.json").write_text(json.dumps({
        "curated": "stub", "entries": [
            {"id": "e-1", "title": "Alpha", "path": os.environ["STUB_ROOT"] + "/alpha.md",
             "project": "walk", "project_root": os.environ["STUB_ROOT"],
             "ask": "approve if it holds", "context": "first", "urgency": "high"}]}))
    print("Project notes are in place; alpha.md is in your first batch.")
elif "write the proposal only" in argv or "editable desk proposal" in argv:
    print("stub proposal")
else:
    print("stub curator: no branch matched")
"""


def ok(msg):
    print(f"STRANGER OK {msg}")


def fail(msg):
    print(f"STRANGER FAIL {msg}")
    raise SystemExit(1)


def run(args, env, cwd=None, check=True, **kw):
    p = subprocess.run(args, env=env, cwd=cwd, capture_output=True,
                       text=True, **kw)
    if check and p.returncode != 0:
        fail(f"{' '.join(map(str, args))} → exit {p.returncode}\n"
             f"{p.stdout[-400:]}{p.stderr[-400:]}")
    return p


def ephemeral_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    if port == LIVE_PORT:
        return ephemeral_port()
    return port


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="kettle-install-walk-"))
    home = work / "home"; home.mkdir()
    bindir = work / "bin"; bindir.mkdir()
    venv = work / "kettle-venv"
    try:
        # --- INSTALL.md: clone, venv, editable install -------------------
        run([sys.executable, "-m", "venv", str(venv)], env=os.environ.copy())
        pip = venv / "bin" / "pip"
        run([str(pip), "install", "-e", str(REPO)], env=os.environ.copy())
        ok("venv + pip install -e .")

        # Curated PATH: only this venv's scripts + git/python3 — keeps the
        # real kettle/kettle-tui unreachable for the bare `kettle` step.
        for name in ("kettle", "kettle-web", "python3", "git"):
            src = shutil.which(name)
            venv_bin = venv / "bin" / name
            (bindir / name).symlink_to(
                venv_bin if venv_bin.exists() else src)
        # bindir first so no other kettle/kettle-tui can win lookup; the
        # system dirs stay for tools the server legitimately shells out to.
        env = {"HOME": str(home), "TERM": "dumb",
               "PATH": f"{bindir}:/usr/bin:/bin"}
        proj = home / "drafts"; proj.mkdir()  # registration fences to HOME
        (proj / "alpha.md").write_text("# alpha\n\nA first draft.\n")

        # Curator first: doctor reports provider-cli red until one is
        # configured (INSTALL.md § Auth). settings.json sits beside
        # projects.json in the user registry dir.
        stub = work / "stub_curator.py"
        stub.write_text(STUB)
        stub.chmod(0o755)
        env2 = dict(env, STUB_DESK=str(proj / ".kettle"),
                    STUB_ROOT=str(proj))
        if sys.platform == "darwin":
            regdir = home / "Library" / "Application Support" / "Kettle"
        else:
            regdir = home / ".local" / "share" / "kettle"
        regdir.mkdir(parents=True, exist_ok=True)
        (regdir / "settings.json").write_text(json.dumps(
            {"curator": {"provider": "cli",
                         "command": str(stub)}}))

        # --- kettle --version / doctor / projects -----------------------
        v = run(["kettle", "--version"], env=env)
        if "kettle" not in v.stdout or "api" not in v.stdout:
            fail(f"unexpected --version output: {v.stdout.strip()}")
        ok(f" kettle --version → {v.stdout.strip()}")

        d = run(["kettle", "doctor"], env=env)
        bad = [l for l in d.stdout.splitlines() if "FAIL" in l]
        if bad:
            fail("kettle doctor rows red:\n" + "\n".join(bad))
        ok("kettle doctor — all rows green")

        run(["kettle", "projects"], env=env)
        ok("kettle projects — ran (no desks yet)")

        # --- register + found -------------------------------------------
        a = run(["kettle", "add", str(proj), "--name", "walk", "--note",
                 "review my drafts and flag what needs a second reader"],
                env=env2)
        if "registered" not in a.stdout:
            fail(f"kettle add: {a.stdout}{a.stderr}")
        ok("kettle add — registered under fake HOME")

        f = run(["kettle", "found", "walk"], env=env2, check=False)
        desk = proj / ".kettle"
        if not (desk / "PROJECT.md").exists():
            fail(f"kettle found left no desk: {f.stdout[-300:]}{f.stderr[-300:]}")
        ok("kettle found — stub curator seeded the desk")

        # --- web boot on an explicit non-4242 port -----------------------
        port = ephemeral_port()
        srvlog = work / "server.log"
        logfh = srvlog.open("w")
        proc = subprocess.Popen(
            ["kettle-web", "--port", str(port), "--no-open"],
            env=env2, stdout=logfh, stderr=logfh)
        try:
            discovery = home / ".cache" / "kettle" / "server.json"
            token = None
            for _ in range(80):
                if proc.poll() is not None:
                    logfh.flush()
                    fail(f"server exited rc={proc.returncode}: "
                         f"{srvlog.read_text(errors='replace')[-400:]}")
                if discovery.exists():
                    try:
                        token = json.loads(
                            discovery.read_text()).get("token")
                        if token:
                            break
                    except json.JSONDecodeError:
                        pass
                time.sleep(0.25)
            if not token:
                fail(f"server never wrote a discovery token: "
                     f"{srvlog.read_text(errors='replace')[-400:]}")
            if port == LIVE_PORT:
                fail("ephemeral allocator yielded 4242")
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/ping",
                headers={TOKEN_HEADER: token})
            with urllib.request.urlopen(req, timeout=10) as r:
                body = json.loads(r.read())
            if body.get("app") not in {"kettle", "setsweep"}:
                fail(f"/api/ping answered unexpected body: {body}")
            ok(f"kettle-web on :{port} — /api/ping 200 with discovery token")
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/", timeout=10) as r:
                if r.status != 200:
                    fail(f"GET / → {r.status}")
            ok("GET / — real sitting page")
        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            logfh.close()
        time.sleep(0.5)
        # The server does not remove its discovery record on shutdown — a
        # stale record is normal, and doctor is the reaper.
        d2 = run(["kettle", "doctor"], env=env2)  # exits nonzero on FAIL
        if discovery.exists():
            fail("doctor left the dead server's discovery record")
        ok("SIGTERM — server down; doctor reaped the stale discovery record")
        ok("close — literal INSTALL walk complete; no port 4242 touched")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
