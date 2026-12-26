"""Exercise the refresh capture through Kettle with a deterministic provider CLI."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.judge.brief_refresh import FIXTURE, REPO, fixture_manifest, queue_violations, read_queue, seed


STUB = '''#!/usr/bin/env python3
import json
from pathlib import Path
import sys

if "--version" in sys.argv:
    print("offline test provider")
    sys.exit(0)
mode = Path(sys.argv[0]).name
path = Path(".kettle/runtime/queue.json")
queue = json.loads(path.read_text())
for row in queue["entries"]:
    if mode != "noop":
        row["brief"] = "A refreshed brief about " + row["id"]
        row["ask"] = "A new question about " + row["id"]
if mode == "metadata":
    queue["entries"][0]["review_context"]["order"] = True
if mode == "resumed":
    Path(".kettle/runtime/session.json").write_text(json.dumps({"unrelated":"previous session state"}))
if mode == "source":
    Path("exporter.py").write_text("altered")
path.write_text("{" if mode == "invalid" else json.dumps(queue))
sid = ["stub-session"] if mode == "bad_session" else "stub-session"
print(json.dumps({"type":"system", "subtype":"init", "session_id":sid, "model":"test"}))
if mode == "failed_exit":
    sys.exit(3)
if mode != "incomplete":
    print(json.dumps({"type":"result", "subtype":"error_during_execution" if mode == "agent_error" else "success",
                      "is_error":mode == "agent_error", "usage":{}}))
'''


class BriefRefreshCaptureTest(unittest.TestCase):
    def test_live_entry_point_with_offline_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            for mode, failure in (
                ("success", None),
                ("noop", "still contains its seed text"),
                ("metadata", "protected entry fields"),
                ("source", "protected file changed: exporter.py"),
                ("invalid", "invalid resulting queue"),
                ("incomplete", "missing successful terminal event"),
                ("agent_error", "error_during_execution"),
                ("failed_exit", "curator exited 3"),
                ("resumed", "session record does not match the fresh invocation"),
                ("bad_session", "provider reported an invalid session identity"),
            ):
                with self.subTest(mode=mode):
                    stub = tmp / mode
                    stub.write_text(STUB)
                    stub.chmod(0o700)
                    out = tmp / f"{mode}-capture"
                    proc = subprocess.run(
                        [sys.executable, "-m", "tools.judge.brief_refresh", "--provider", "cli",
                         "--model", "test", "--command", str(stub), "--out", str(out)],
                        cwd=REPO, capture_output=True, text=True, check=False,
                    )
                    report = json.loads((out / "result.json").read_text())
                    # Kettle reports these provider errors on its stream and exits zero.
                    if mode != "bad_session":
                        self.assertEqual(report["cli_exit"], 0)
                    self.assertEqual(report["valid"], failure is None)
                    if failure:
                        self.assertEqual(proc.returncode, 1)
                        self.assertIn(failure, proc.stderr)
                    else:
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        self.assertIn("VALID", proc.stdout)
                        self.assertEqual(report["entry_count"], 10)
                        invocation = json.loads((out / "invocation.json").read_text())
                        self.assertIsNone(invocation["requested_session"])
                        self.assertIn((out / "prompt.txt").read_text(), invocation["argv"])
                        self.assertNotIn("answer-key.md", (out / "files-before.json").read_text())
                        self.assertIn("stub-session", (out / "provider.log").read_text())
                        self.assertFalse(Path(invocation["cwd"]).exists())

    def test_malformed_queue_cannot_hide_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.json"
            for text in ('{"entries":[],"entries":[]}', '{"extra":NaN}', '{"extra":Infinity}'):
                with self.subTest(text=text):
                    path.write_text(text)
                    with self.assertRaises(ValueError):
                        read_queue(path)

    def test_membership_order_and_top_level_metadata_survive(self):
        original = json.loads((FIXTURE / "queue.json").read_text())
        output = copy.deepcopy(original)
        for entry in output["entries"]:
            entry.update(brief="Rewritten brief.", ask="New question?")
        self.assertEqual(queue_violations(original, output), [])
        output["entries"].reverse()
        self.assertTrue(any("order" in reason for reason in queue_violations(original, output)))
        output["entries"].pop()
        output["fixture_revision"] = True
        errors = queue_violations(original, output)
        self.assertIn("entry count changed", errors)
        self.assertIn("top-level queue fields changed", errors)

    def test_generated_python_cache_is_outside_the_seed(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            fixture = tmp / "fixture"
            shutil.copytree(FIXTURE, fixture)
            original = fixture_manifest(fixture)
            generated = fixture / "project/__pycache__"
            generated.mkdir(exist_ok=True)
            (generated / "exporter.pyc").write_bytes(b"generated bytecode")
            self.assertEqual(fixture_manifest(fixture), original)
            with patch("tools.judge.brief_refresh.FIXTURE", fixture):
                project = tmp / "stockroom"
                seed(project)
            self.assertFalse((project / "__pycache__").exists())
