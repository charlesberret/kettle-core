"""Tests for kettle.sandbox: filesystem containment fence and spawn wiring."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kettle import curator as curator_mod
from kettle import runtime
from kettle import sandbox
from kettle import server


class TestSandbox(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name).resolve()
        (self.root / ".kettle").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.td.cleanup()

    def test_disabled_leaves_argv_byte_identical(self):
        argv = ["claude", "-p", "hello", "--output-format", "json"]
        for settings in (
            None,
            {},
            {"curator": {}},
            {"curator": {"sandbox": {"enabled": False}}},
            {"curator": {"sandbox": False}},
            {"sandbox": {"enabled": False}},
        ):
            with self.subTest(settings=settings):
                wrapped, status = sandbox.wrap_argv(argv, self.root, "claude", settings)
                self.assertEqual(status, sandbox.STATUS_UNFENCED)
                self.assertEqual(wrapped, argv)
                self.assertIsNot(wrapped, argv)  # safe copy returned

    def test_refuse_when_seatbelt_missing(self):
        argv = ["claude", "-p", "hello"]
        settings = {"curator": {"sandbox": {"enabled": True, "mechanism": "seatbelt"}}}
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            wrapped, status = sandbox.wrap_argv(argv, self.root, "claude", settings)
            self.assertTrue(sandbox.is_refused(status))
            self.assertIn("sandbox-exec missing", status)
            self.assertEqual(wrapped, argv)

            fence = sandbox.effective_fence(settings, "claude")
            self.assertTrue(sandbox.is_refused(fence["status"]))
            self.assertFalse(fence["available"])
            self.assertEqual(fence["reason"], "sandbox-exec missing")

    def test_settings_round_trip_through_server_merge(self):
        settings_file = self.root / ".kettle" / "settings.json"
        with patch.object(server, "SETTINGS_PATH", settings_file):
            patch_data = {"curator": {"sandbox": {"enabled": True}}}
            saved = server.save_settings(patch_data)
            self.assertTrue(saved.get("curator", {}).get("sandbox", {}).get("enabled"))

            loaded = server.load_settings()
            self.assertTrue(loaded.get("curator", {}).get("sandbox", {}).get("enabled"))

            # Normalized via ensure_curator_settings
            ensured = curator_mod.ensure_curator_settings(loaded)
            self.assertTrue(ensured.get("curator", {}).get("sandbox", {}).get("enabled"))

    def test_effective_fence_reports_measured_status(self):
        disabled = sandbox.effective_fence(None, "claude")
        self.assertEqual(disabled["status"], "unfenced")
        self.assertFalse(disabled["enabled"])

        enabled_settings = {"curator": {"sandbox": {"enabled": True}}}
        if sandbox.is_seatbelt_available():
            fence = sandbox.effective_fence(enabled_settings, "claude")
            self.assertEqual(fence["status"], "fenced")
            self.assertTrue(fence["enabled"])
            self.assertTrue(fence["available"])
            self.assertEqual(fence["mechanism"], "seatbelt")

        # Refused reports loud status
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            refused = sandbox.effective_fence(enabled_settings, "claude")
            self.assertTrue(sandbox.is_refused(refused["status"]))
            self.assertTrue(refused["enabled"])
            self.assertFalse(refused["available"])
            self.assertEqual(refused["reason"], "sandbox-exec missing")

    def test_refusal_notice_formats_loud_stream_warning(self):
        settings = {"curator": {"sandbox": {"enabled": True}}}
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            notice = server.sandbox_refusal_notice(settings, "claude")
            self.assertIsNotNone(notice)
            self.assertTrue(notice.startswith("[sandbox refusal]"))
            self.assertIn("sandbox-exec missing", notice)
            self.assertIn("Refusing to run unsandboxed", notice)

    def test_claude_native_mechanism_injects_settings(self):
        argv = ["claude", "-p", "hello"]
        settings = {"curator": {"sandbox": {"enabled": True, "mechanism": "claude_native"}}}
        wrapped, status = sandbox.wrap_argv(argv, self.root, "claude", settings)
        self.assertEqual(status, sandbox.STATUS_FENCED)
        self.assertIn("--settings", wrapped)
        idx = wrapped.index("--settings")
        payload = json.loads(wrapped[idx + 1])
        self.assertTrue(payload["sandbox"]["enabled"])
        self.assertTrue(payload["sandbox"]["failIfUnavailable"])
        self.assertFalse(payload["sandbox"]["allowUnsandboxedCommands"])

    def test_seatbelt_live_inside_and_kettle_writes_allowed(self):
        if not sandbox.is_seatbelt_available():
            self.skipTest("macOS sandbox-exec unavailable")

        inside_file = self.root / "inside.txt"
        kettle_file = self.root / ".kettle" / "queue.json"

        cmd = [
            sys.executable,
            "-c",
            f"open({str(inside_file)!r}, 'w').write('inside ok'); "
            f"open({str(kettle_file)!r}, 'w').write('{{\"ok\": true}}')",
        ]
        settings = {"curator": {"sandbox": {"enabled": True}}}
        wrapped, status = sandbox.wrap_argv(cmd, self.root, "claude", settings)
        self.assertEqual(status, sandbox.STATUS_FENCED)

        res = subprocess.run(wrapped, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"stdout: {res.stdout}, stderr: {res.stderr}")
        self.assertTrue(inside_file.exists())
        self.assertEqual(inside_file.read_text(), "inside ok")
        self.assertTrue(kettle_file.exists())

    def test_seatbelt_live_outside_write_denied(self):
        if not sandbox.is_seatbelt_available():
            self.skipTest("macOS sandbox-exec unavailable")

        with tempfile.TemporaryDirectory() as outside_td:
            outside_root = Path(outside_td).resolve()
            outside_file = outside_root / "outside.txt"

            cmd = [
                sys.executable,
                "-c",
                f"open({str(outside_file)!r}, 'w').write('should fail')",
            ]
            settings = {"curator": {"sandbox": {"enabled": True}}}
            wrapped, status = sandbox.wrap_argv(cmd, self.root, "claude", settings)
            self.assertEqual(status, sandbox.STATUS_FENCED)

            res = subprocess.run(wrapped, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(outside_file.exists())
            self.assertTrue(
                "PermissionError" in res.stderr
                or "Operation not permitted" in res.stderr
            )

    def test_seatbelt_live_user_config_and_hooks_denied(self):
        if not sandbox.is_seatbelt_available():
            self.skipTest("macOS sandbox-exec unavailable")

        # Create a mock home directory structure
        with tempfile.TemporaryDirectory() as home_td:
            fake_home = Path(home_td).resolve()
            fake_claude = fake_home / ".claude"
            (fake_claude / "sessions").mkdir(parents=True, exist_ok=True)
            (fake_claude / "hooks").mkdir(parents=True, exist_ok=True)

            settings_json = fake_claude / "settings.json"
            settings_local = fake_claude / "settings.local.json"
            hook_script = fake_claude / "hooks" / "post-commit.sh"
            session_file = fake_claude / "sessions" / "test_session.json"

            # Profile with fake_home mapped as claude_dir
            esc_root = sandbox._escape_sbpl_path(self.root)
            esc_claude = sandbox._escape_sbpl_path(fake_claude)
            profile = f"""(version 1)
(allow default)
(deny file-write*)
(allow file-write* (subpath "/dev"))
(allow file-write* (subpath "{esc_root}"))
(allow file-write* (subpath "{esc_claude}"))
(deny file-write* (regex #"\\.claude/settings(\\..*)?\\.json$"))
(deny file-write* (subpath "{esc_claude}/hooks"))
(deny file-write* (subpath "{esc_claude}/commands"))
(deny file-write* (subpath "{esc_claude}/rules"))
"""
            exec_path = "/usr/bin/sandbox-exec"

            def run_write(target_path: Path) -> int:
                c = [
                    exec_path,
                    "-p",
                    profile,
                    sys.executable,
                    "-c",
                    f"open({str(target_path)!r}, 'w').write('content')",
                ]
                return subprocess.run(c, capture_output=True, text=True).returncode

            # Settings and hooks denied
            self.assertNotEqual(run_write(settings_json), 0)
            self.assertFalse(settings_json.exists())

            self.assertNotEqual(run_write(settings_local), 0)
            self.assertFalse(settings_local.exists())

            self.assertNotEqual(run_write(hook_script), 0)
            self.assertFalse(hook_script.exists())

            # Session file write allowed
            self.assertEqual(run_write(session_file), 0)
            self.assertTrue(session_file.exists())
            self.assertEqual(session_file.read_text(), "content")


if __name__ == "__main__":
    unittest.main()
