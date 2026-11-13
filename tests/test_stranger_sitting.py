#!/usr/bin/env python3
"""The scripted stranger sitting, run as a subprocess.

tools/stranger_sitting.py walks a full sitting — register, found, approve,
comment, sweep, close — against a stub curator on an ephemeral port in an
isolated HOME and registry. This test only asserts the walk completes: the
script itself carries the per-step assertions.
"""

import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools" / "stranger_sitting.py"


class StrangerSittingTests(unittest.TestCase):

    def test_stranger_sitting_exits_zero(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT)],
            cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            self.fail(
                f"stranger sitting timed out\nstdout:\n{out}\n\nstderr:\n{err}")
        self.assertEqual(
            proc.returncode, 0,
            f"stdout:\n{out}\n\nstderr:\n{err}")
        for step in ("register", "interview", "propose", "found",
                     "approve", "comment", "sweep", "close"):
            self.assertIn(f"STRANGER OK {step}", out)


if __name__ == "__main__":
    unittest.main()
