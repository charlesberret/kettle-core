#!/usr/bin/env python3
"""The scripted legacy-desk stranger scenario, run as a subprocess.

tools/stranger_setsweep.py walks the pre-Kettle desk shapes — a `.setsweep/`
desk carried in a legacy registry founded through the fallback, a split desk
refused by doctor + migrate, register adopting a `.setsweep/` folder, and
`kettle migrate` dry-run/--apply — against a stub curator on an ephemeral
port in an isolated HOME. This test only asserts the walk completes: the
script itself carries the per-step assertions.
"""

import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools" / "stranger_setsweep.py"


class StrangerSetsweepTests(unittest.TestCase):

    def test_stranger_setsweep_exits_zero(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT)],
            cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            self.fail(
                f"stranger setsweep timed out\nstdout:\n{out}\n\nstderr:\n{err}")
        self.assertEqual(
            proc.returncode, 0,
            f"stdout:\n{out}\n\nstderr:\n{err}")
        for step in ("registry-fallback", "legacy-found", "register-adopts",
                     "split-prefers-kettle", "doctor-split", "migrate-dry",
                     "migrate-blocked", "migrate-apply", "close"):
            self.assertIn(f"STRANGER OK {step}", out)


if __name__ == "__main__":
    unittest.main()
