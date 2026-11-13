#!/usr/bin/env python3
"""The scripted stranger sitting, run as a subprocess.

tools/stranger_sitting.py walks a full sitting — register, found, approve,
comment, sweep, close — against a stub curator on an ephemeral port in an
isolated HOME and registry. This test only asserts the walk completes: the
script itself carries the per-step assertions.
"""

import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools" / "stranger_sitting.py"


class StrangerSittingTests(unittest.TestCase):

    def test_stranger_sitting_exits_zero(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=str(REPO), capture_output=True, text=True, timeout=60)
        self.assertEqual(
            proc.returncode, 0,
            f"stdout:\n{proc.stdout}\n\nstderr:\n{proc.stderr}")
        for step in ("register", "interview", "propose", "found",
                     "approve", "comment", "sweep", "close"):
            self.assertIn(f"STRANGER OK {step}", proc.stdout)


if __name__ == "__main__":
    unittest.main()
