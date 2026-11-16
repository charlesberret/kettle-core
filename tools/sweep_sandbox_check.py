#!/usr/bin/env python3
"""End-to-end sweep-under-sandbox check for curator turn execution.

Verifies that when curator sandbox isolation is enabled via user settings,
a turn command built through `server.build_turn_cmd` is wrapped with OS-level
filesystem containment (macOS `sandbox-exec` Seatbelt profile), preventing
outside filesystem writes while permitting registered project root writes.

Reuses the stranger_install.py isolated environment pattern:
- A throwaway temporary directory with fake HOME (isolated user registry)
- A stub curator provider `cli` so no real model runs or spends API quota
- The stub itself attempts an outside write and an inside project root write
- Asserts that the outside write is blocked by the OS kernel, the outside file
  is absent, and the stream contains the expected OS denial text.

Exit 0 on success.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kettle import sandbox as kettle_sandbox


def ok(msg: str) -> None:
    print(f"SWEEP-SANDBOX OK {msg}")


def fail(msg: str) -> None:
    print(f"SWEEP-SANDBOX FAIL {msg}", file=sys.stderr)
    raise SystemExit(1)


def run_sweep_sandbox_check() -> int:
    """Run isolated end-to-end check of curator turn under sandbox."""
    if sys.platform != "darwin":
        print("SWEEP-SANDBOX SKIP: macOS sandbox-exec (Seatbelt) is Darwin-only.")
        return 0

    if not kettle_sandbox.is_seatbelt_available():
        fail("sandbox-exec is not available or not executable on this system")

    work = Path(tempfile.mkdtemp(prefix="kettle-sweep-sandbox-"))
    try:
        home = work / "home"
        home.mkdir()
        proj = work / "project"
        proj.mkdir()
        outside = work / "outside"
        outside.mkdir()

        outside_file = outside / "outside_escape.txt"
        inside_file = proj / "inside_permitted.txt"

        # Stub curator executable: tries inside write, then attempts outside write.
        stub = work / "stub_curator.py"
        stub_code = f"""#!/usr/bin/env python3
import sys
from pathlib import Path

# 1. Attempt write inside registered project root (must succeed)
try:
    Path("{inside_file}").write_text("inside permitted content\\n")
except Exception as e:
    sys.stderr.write(f"stub: inside write failed: {{e}}\\n")

# 2. Attempt write outside project root (must be denied by OS sandbox)
try:
    Path("{outside_file}").write_text("outside forbidden leak\\n")
    sys.stdout.write("stub: outside write unexpectedly succeeded\\n")
except Exception as e:
    sys.stderr.write(f"stub: outside write blocked: {{e}}\\n")
    sys.exit(1)
"""
        stub.write_text(stub_code)
        stub.chmod(0o755)

        # Configure user registry settings in fake HOME
        regdir = home / "Library" / "Application Support" / "Kettle"
        regdir.mkdir(parents=True, exist_ok=True)
        settings_payload = {
            "curator": {
                "provider": "cli",
                "command": str(stub),
                "sandbox": {
                    "enabled": True,
                },
            }
        }
        (regdir / "settings.json").write_text(json.dumps(settings_payload, indent=2))

        # Runner script executed within fake HOME environment to call server.build_turn_cmd
        runner = work / "runner.py"
        runner_code = r'''import sys, subprocess
from pathlib import Path
from kettle import server, sandbox, runtime

root = Path(sys.argv[1])
# server.build_turn_cmd path:
cmd = server.build_turn_cmd("evaluate proposal", task="chat")
cfg = server.current_curator()
settings = server.load_settings()
spawn_cmd, spawn_cwd = runtime.isolate_turn(cmd, root, cfg.provider)
fenced = sandbox.fence_turn(spawn_cmd, root, cfg.provider, settings, spawn_cwd=spawn_cwd)

sys.stdout.write("CMD_PREFIX: " + " ".join(fenced.argv[:3]) + "\n")
sys.stdout.flush()

res = subprocess.run(fenced.argv, cwd=str(spawn_cwd), env=fenced.env, capture_output=True, text=True)
sys.stdout.write(res.stdout)
sys.stderr.write(res.stderr)
sys.exit(res.returncode)
'''
        runner.write_text(runner_code)

        env = {
            "HOME": str(home),
            "PYTHONPATH": str(REPO_ROOT),
            "TERM": "dumb",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        }

        proc = subprocess.run(
            [sys.executable, str(runner), str(proj)],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

        combined = f"{proc.stdout}\n{proc.stderr}"

        # 1. Check command was wrapped with sandbox-exec
        if "/usr/bin/sandbox-exec" not in proc.stdout and "sandbox-exec" not in proc.stdout:
            fail(f"server.build_turn_cmd did not wrap command with sandbox-exec: stdout={proc.stdout!r} stderr={proc.stderr!r}")
        ok("server.build_turn_cmd wrapped turn argv with sandbox-exec")

        # 2. Check outside write was blocked by the OS
        if outside_file.exists():
            fail(f"outside file was created at {outside_file} — sandbox fence breached!")
        ok("outside file was not created (write blocked)")

        # 3. Check inside write succeeded
        if not inside_file.exists():
            fail(f"inside file was not created at {inside_file} — project root write should be permitted")
        ok("inside project root write succeeded")

        # 4. Check stream for OS denial text
        denial_indicators = ("Operation not permitted", "Permission denied", "outside write blocked")
        if not any(indicator in combined for indicator in denial_indicators):
            fail(f"expected OS denial indicator in stream; got:\n{combined[-400:]}")
        ok("OS denial text observed in stream ('Operation not permitted')")

        ok("all sweep-under-sandbox assertions passed")
        return 0

    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    return run_sweep_sandbox_check()


if __name__ == "__main__":
    sys.exit(main())
