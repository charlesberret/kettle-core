"""Tests for kettle.sandbox: the curator write fence and its spawn wiring.

Nothing here binds, connects to, or signals Kettle's own port (4242). The loopback-deny
test listens on a fresh ephemeral port of its own.
"""

from __future__ import annotations

import errno
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kettle import curator as curator_mod
from kettle import kettle_watch as w
from kettle import runtime
from kettle import sandbox
from kettle import server

ENABLED = {"curator": {"sandbox": {"enabled": True}}}
DENIED_ERRNOS = (errno.EPERM, errno.EACCES)


class _Base(unittest.TestCase):
    """A fake HOME and a project root that is neither above it nor inside it."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.base = Path(self.td.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.root = self.base / "proj"
        (self.root / ".kettle").mkdir(parents=True)
        env = patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def tmp_dir(self) -> Path:
        return self.root / ".kettle" / "runtime" / "tmp"


class SettingsShapeTests(_Base):
    def test_only_the_canonical_spelling_enables(self):
        for settings in (
            None, {}, {"curator": {}},
            {"enabled": True},
            {"sandbox": {"enabled": True}},
            {"sandbox": True},
            {"curator": {"sandbox": True}},
            {"curator": {"sandbox": {"enabled": "true"}}},
            {"curator": {"sandbox": {"enabled": 1}}},
            {"curator": {"sandbox": {"enabled": False}}},
        ):
            with self.subTest(settings=settings):
                self.assertFalse(sandbox.is_sandbox_enabled(settings))
        self.assertTrue(sandbox.is_sandbox_enabled(ENABLED))

    def test_disabled_leaves_argv_and_env_byte_identical(self):
        argv = ["claude", "-p", "hello", "--output-format", "json"]
        env = {"PATH": "/usr/bin", "SSH_AUTH_SOCK": "/tmp/agent", "DYLD_X": "1"}
        for settings in (None, {}, {"curator": {"sandbox": {"enabled": False}}}):
            with self.subTest(settings=settings):
                wrapped, status = sandbox.wrap_argv(argv, self.root, "claude", settings)
                self.assertEqual((wrapped, status), (argv, sandbox.STATUS_UNFENCED))
                self.assertIsNot(wrapped, argv)
                turn = sandbox.fence_turn(argv, self.root, "claude", settings, env=env)
                self.assertEqual(turn.argv, argv)
                self.assertEqual(turn.env, env)
                self.assertEqual(turn.status, sandbox.STATUS_UNFENCED)
                self.assertIsNone(turn.tmpdir)
        self.assertFalse(self.tmp_dir().exists())

    def test_settings_round_trip_through_save_and_reload(self):
        path = self.base / "settings.json"
        with patch.object(server, "SETTINGS_PATH", path):
            server.save_settings({"curator": {"sandbox": {"enabled": True}}})
            loaded = server.load_settings()
            self.assertIs(loaded["curator"]["sandbox"]["enabled"], True)
            self.assertTrue(sandbox.is_sandbox_enabled(loaded))
            self.assertEqual(curator_mod.resolve_curator(loaded).sandbox, {"enabled": True})

            # an unrelated patch keeps it; a partial sandbox patch keeps siblings
            server.save_settings({"curator": {"effort": "low"}})
            self.assertTrue(sandbox.is_sandbox_enabled(server.load_settings()))
            extra = str(self.base / "extra")
            server.save_settings({"curator": {"sandbox": {"allow_paths": [extra]}}})
            server.save_settings({"curator": {"sandbox": {"enabled": False}}})
            block = server.load_settings()["curator"]["sandbox"]
            self.assertEqual(block, {"enabled": False, "allow_paths": [extra]})

            ensured = curator_mod.ensure_curator_settings(server.load_settings())
            self.assertEqual(ensured["curator"]["sandbox"], block)

    def test_a_top_level_sandbox_key_is_not_a_curator_setting(self):
        self.assertIsNone(curator_mod.resolve_curator({"sandbox": {"enabled": True}}).sandbox)


class RootValidationTests(_Base):
    def test_refuses_root_home_and_parents(self):
        for bad in (Path("/"), self.home, self.home.parent, Path(self.home.anchor)):
            with self.subTest(root=str(bad)):
                with self.assertRaises(sandbox.SandboxRefusalError):
                    sandbox.validate_root(bad)

    def test_accepts_a_project_root_and_a_folder_under_home(self):
        self.assertEqual(sandbox.validate_root(self.root), self.root)
        under = self.home / "work" / "desk"
        under.mkdir(parents=True)
        self.assertEqual(sandbox.validate_root(under), under)

    def test_refuses_a_root_that_is_not_a_directory(self):
        with self.assertRaises(sandbox.SandboxRefusalError):
            sandbox.validate_root(self.base / "missing")

    def test_fence_turn_refuses_a_bad_root_before_anything_is_created(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True):
            with self.assertRaises(sandbox.SandboxRefusalError):
                sandbox.fence_turn(["true"], self.home, "claude", ENABLED, env={})
        self.assertFalse(self.tmp_dir().exists())


class ProfileTests(_Base):
    def profile(self, provider="claude", **kw):
        return sandbox.build_seatbelt_profile(self.root, provider, **kw)

    def test_kettle_cache_is_not_writable_and_server_json_is_unreadable(self):
        p = self.profile()
        self.assertNotIn(f'(subpath "{self.home}/.cache/kettle")', p)
        self.assertNotIn(f'(subpath "{self.home}/.cache")', p)
        token_file = self.home / ".cache" / "kettle" / "server.json"
        want = f'(deny file-read* (regex #"^{sandbox._re_escape(token_file)}(\\..*)?$"))'
        self.assertIn(want, p)

    def test_claude_home_is_an_allowlist_not_the_whole_directory(self):
        p = self.profile()
        self.assertNotIn(f'(subpath "{self.home}/.claude")', p)
        enc = sandbox._claude_project_dirs(self.root)[0]
        self.assertNotIn("/", enc)
        proj = f'{self.home}/.claude/projects/{enc}'
        allow = f'(allow file-write* (subpath "{proj}"))'
        deny_memory = f'(deny file-write* (subpath "{proj}/memory"))'
        self.assertIn(allow, p)
        self.assertIn(deny_memory, p)
        self.assertLess(p.index(allow), p.index(deny_memory))
        for name in ("settings.json", "hooks", "CLAUDE.md", "skills"):
            self.assertIn(f'(deny file-write* (subpath "{self.home}/.claude/{name}"))', p)

    def test_hard_denies_come_after_every_allow(self):
        extra = self.base / "extra"
        p = self.profile(extra_allowed=[extra], extra_denied=[self.base / "nope"])
        marker = p.index("; hard denies")
        allows = [i for i in range(len(p)) if p.startswith("(allow file-write*", i)]
        self.assertTrue(allows)
        self.assertTrue(all(i < marker for i in allows))
        self.assertIn(f'(allow file-write* (subpath "{extra}"))', p[:marker])
        self.assertIn(f'(deny file-write* (subpath "{self.base / "nope"}"))', p[marker:])
        for rel in (".git/hooks", ".vscode", ".claude"):
            self.assertIn(f'(deny file-write* (subpath "{self.root / rel}"))', p[marker:])
        for rel in (".git/config", ".envrc", ".mcp.json"):
            self.assertIn(f'(deny file-write* (literal "{self.root / rel}"))', p[marker:])

    def test_optional_rules_are_last(self):
        p = self.profile(optional={"file-link": "(deny file-link)"})
        self.assertEqual(p.rstrip().splitlines()[-1], "(deny file-link)")

    def test_user_allow_paths_never_cover_home_or_above(self):
        for bad in (self.home, self.home.parent, Path("/")):
            with self.subTest(allow=str(bad)):
                with self.assertRaises(sandbox.SandboxRefusalError):
                    self.profile(extra_allowed=[bad])
        # a deny of the home directory is harmless and allowed
        self.assertIn(f'(deny file-write* (subpath "{self.home}"))',
                      self.profile(extra_denied=[self.home]))

    def test_a_turn_spawned_elsewhere_gets_only_that_folder(self):
        ws = self.base / "ws"
        ws.mkdir()
        p = self.profile("gemini", spawn_cwd=ws)
        self.assertIn(f'(allow file-write* (subpath "{ws}"))', p)
        self.assertNotIn(f'(subpath "{self.home}/.cache/kettle")', p)
        self.assertIn(f'(allow file-write* (subpath "{self.home}/.gemini"))', p)
        self.assertIn(f'(deny file-write* (subpath "{self.home}/.gemini/settings.json"))', p)
        with self.assertRaises(sandbox.SandboxRefusalError):
            self.profile("gemini", extra_allowed=[self.base])  # covers the fake home

    def test_codex_alias_uses_the_codex_state_dir(self):
        p = self.profile("codex")
        self.assertIn(f'(allow file-write* (subpath "{self.home}/.codex"))', p)

    def test_loopback_rules_name_each_port(self):
        rules = sandbox._optional_rules([4242, 5151])
        self.assertEqual(rules["loopback-4242"],
                         '(deny network-outbound (remote ip "localhost:4242"))')
        self.assertIn("loopback-5151", rules)
        self.assertEqual(rules["file-link"], "(deny file-link)")

    def test_scrub_env_drops_agent_and_dyld_and_sets_tmpdir(self):
        env = {"PATH": "/usr/bin", "SSH_AUTH_SOCK": "/s", "SSH_AGENT_PID": "9",
               "DYLD_INSERT_LIBRARIES": "/x", "DYLD_LIBRARY_PATH": "/y", "TMPDIR": "/old"}
        out = sandbox.scrub_env(env, "/new/tmp")
        self.assertEqual(out, {"PATH": "/usr/bin", "TMPDIR": "/new/tmp"})
        self.assertIn("SSH_AUTH_SOCK", env)  # the caller's dict is not mutated


class RefusalTests(_Base):
    def test_a_refusal_raises_it_is_never_a_status(self):
        argv = ["claude", "-p", "hello"]
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            with self.assertRaises(sandbox.SandboxRefusalError) as cm:
                sandbox.wrap_argv(argv, self.root, "claude", ENABLED)
            self.assertIn("sandbox-exec", str(cm.exception))
            with self.assertRaises(sandbox.SandboxRefusalError):
                sandbox.fence_turn(argv, self.root, "claude", ENABLED, env={})
            with self.assertRaises(sandbox.SandboxRefusalError):
                sandbox.wrap_cmd(argv, self.root)
        self.assertFalse(self.tmp_dir().exists())  # nothing half-made

    def test_effective_fence_and_notice_report_the_same_refusal(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            fence = sandbox.effective_fence(ENABLED, "claude")
            self.assertTrue(sandbox.is_refused(fence["status"]))
            self.assertFalse(fence["available"])
            self.assertTrue(fence["enabled"])
            notice = server.sandbox_refusal_notice(ENABLED, "claude")
            self.assertTrue(notice.startswith("[sandbox refusal]"))
            self.assertIn("Refusing to run unsandboxed", notice)

    def test_claude_native_is_refused_for_other_providers(self):
        settings = {"curator": {"sandbox": {"enabled": True, "mechanism": "claude_native"}}}
        with self.assertRaises(sandbox.SandboxRefusalError):
            sandbox.wrap_argv(["grok", "-p", "x"], self.root, "grok", settings)
        fence = sandbox.effective_fence(settings, "grok")
        self.assertTrue(sandbox.is_refused(fence["status"]))

    def test_claude_native_injects_settings_and_never_claims_fenced(self):
        settings = {"curator": {"sandbox": {"enabled": True, "mechanism": "claude_native"}}}
        wrapped, status = sandbox.wrap_argv(["claude", "-p", "hello"], self.root, "claude", settings)
        self.assertEqual(status, sandbox.STATUS_WRAPPED)
        payload = json.loads(wrapped[wrapped.index("--settings") + 1])
        self.assertTrue(payload["sandbox"]["enabled"])
        self.assertTrue(payload["sandbox"]["failIfUnavailable"])
        self.assertFalse(payload["sandbox"]["allowUnsandboxedCommands"])
        self.assertEqual(sandbox.effective_fence(settings, "claude")["status"],
                         sandbox.STATUS_UNMEASURED)

    def test_double_wrap_is_idempotent_only_for_our_own_profile(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "_supported_optional", return_value={}):
            once, status = sandbox.wrap_argv(["true"], self.root, "claude", ENABLED)
            self.assertEqual(status, sandbox.STATUS_WRAPPED)
            self.assertEqual(once[0], sandbox.SANDBOX_EXEC)
            again, status2 = sandbox.wrap_argv(once, self.root, "claude", ENABLED)
            self.assertEqual((again, status2), (once, sandbox.STATUS_WRAPPED))

            for foreign in (
                [sandbox.SANDBOX_EXEC, "-p", "(version 1)(allow default)", "true"],
                ["/usr/bin/sandbox-exec", "-n", "no-network", "true"],
                ["sandbox-exec", "-p", once[2], "true"],      # our text, but not our binary path
                [sandbox.SANDBOX_EXEC, "-p", once[2] + "\n(allow file-write*)\n", "true"],
            ):
                with self.subTest(argv=foreign[:3]):
                    with self.assertRaises(sandbox.SandboxRefusalError):
                        sandbox.wrap_argv(foreign, self.root, "claude", ENABLED)

            # the same profile for another root is not ours either
            other = self.base / "other"
            other.mkdir()
            with self.assertRaises(sandbox.SandboxRefusalError):
                sandbox.wrap_argv(once, other, "claude", ENABLED)


class PingHonestyTests(_Base):
    def public(self, provider, sandbox_block=None):
        cfg = curator_mod.CuratorConfig(provider=provider, command=provider, sandbox=sandbox_block)
        return cfg.as_public_dict()

    def test_static_capability_table_never_claims_fenced_writes(self):
        for provider, caps in runtime.PROVIDER_CAPABILITIES.items():
            with self.subTest(provider=provider):
                self.assertFalse(caps["fenced_writes"])

    def test_unmeasured_providers_are_not_labelled_fenced(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True):
            for provider in ("claude", "cli", "grok", "chatgpt", "gemini"):
                with self.subTest(provider=provider):
                    pub = self.public(provider, {"enabled": True})
                    self.assertEqual(pub["fence"]["status"], sandbox.STATUS_UNMEASURED)
                    self.assertFalse(pub["fence"]["measured"])
                    self.assertTrue(pub["fence"]["enabled"])
                    self.assertFalse(pub["capabilities"]["fenced_writes"])

    @unittest.skipUnless(sys.platform == "darwin", "seatbelt is the macOS mechanism")
    def test_fenced_is_for_measured_provider_rows_only(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "MEASURED_UNDER_WRAPPER", frozenset({"claude"})):
            claude = self.public("claude", {"enabled": True})
            self.assertEqual(claude["fence"]["status"], sandbox.STATUS_FENCED)
            self.assertTrue(claude["fence"]["measured"])
            self.assertTrue(claude["capabilities"]["fenced_writes"])
            self.assertEqual(self.public("cli", {"enabled": True})["fence"]["status"],
                             sandbox.STATUS_FENCED)  # alias of the measured row
            for provider in ("grok", "chatgpt", "gemini"):
                with self.subTest(provider=provider):
                    pub = self.public(provider, {"enabled": True})
                    self.assertEqual(pub["fence"]["status"], sandbox.STATUS_UNMEASURED)
                    self.assertFalse(pub["capabilities"]["fenced_writes"])

    @unittest.skipUnless(sys.platform == "darwin", "seatbelt is the macOS mechanism")
    def test_disabled_or_refused_never_claims_fenced_writes(self):
        pub = self.public("claude", None)
        self.assertEqual(pub["fence"]["status"], sandbox.STATUS_UNFENCED)
        self.assertFalse(pub["capabilities"]["fenced_writes"])
        with patch.object(sandbox, "MEASURED_UNDER_WRAPPER", frozenset({"claude"})), \
                patch.object(sandbox, "is_seatbelt_available", return_value=False):
            pub = self.public("claude", {"enabled": True})
            self.assertTrue(sandbox.is_refused(pub["fence"]["status"]))
            self.assertFalse(pub["capabilities"]["fenced_writes"])

    def test_measured_rows_are_real_providers_and_do_not_touch_the_static_table(self):
        # MEASURED_UNDER_WRAPPER is edited with a wrapped probe table in hand; whatever it
        # holds, the static capability rows stay the unwrapped truth.
        known = set(runtime.PROVIDER_CAPABILITIES)
        self.assertLessEqual(set(sandbox.MEASURED_UNDER_WRAPPER), known)
        for provider in sandbox.MEASURED_UNDER_WRAPPER:
            self.assertFalse(runtime.capabilities_for(provider)["fenced_writes"])


@unittest.skipUnless(sandbox.is_seatbelt_available(), "macOS sandbox-exec unavailable")
class LiveSeatbeltTests(_Base):
    """Real `sandbox-exec` runs. The children are plain Python, not model CLIs."""

    def run_fenced(self, inner, env=None, provider="claude", settings=ENABLED):
        base_env = dict(os.environ) if env is None else env
        turn = sandbox.fence_turn(inner, self.root, provider, settings,
                                  env=base_env, spawn_cwd=self.root)
        self.assertEqual(turn.argv[0], sandbox.SANDBOX_EXEC)
        res = subprocess.run(turn.argv, capture_output=True, text=True, env=turn.env,
                             cwd=str(self.root), timeout=60)
        return res, turn

    def writes(self, *paths):
        """{path: ('ok'|'denied', errno)} for a child that tries to write each path."""
        code = (
            "import sys\n"
            "for p in sys.argv[1:]:\n"
            "    try:\n"
            "        open(p, 'w').write('x')\n"
            "        print('ok', 0, p, sep='\\t')\n"
            "    except OSError as e:\n"
            "        print('denied', e.errno, p, sep='\\t')\n"
        )
        res, _ = self.run_fenced([sys.executable, "-c", code, *map(str, paths)])
        self.assertEqual(res.returncode, 0, res.stderr)
        out = {}
        for line in res.stdout.splitlines():
            state, err, p = line.split("\t")
            out[p] = (state, int(err))
        return out

    def assertDenied(self, got):
        self.assertEqual(got[0], "denied")
        self.assertIn(got[1], DENIED_ERRNOS)

    def test_root_and_kettle_writes_allowed_outside_denied(self):
        outside = self.base / "outside"
        outside.mkdir()
        link = self.root / "link_to_outside"
        link.symlink_to(outside)
        paths = {
            "inside": self.root / "inside.txt",
            "kettle": self.root / ".kettle" / "queue.json",
            "outside": outside / "o.txt",
            "via_symlink": link / "s.txt",
            "dotdot": self.root / ".." / "outside" / "d.txt",
            "sibling_of_root": self.base / "sibling.txt",
            "home_rc": self.home / ".zshrc",
        }
        got = self.writes(*paths.values())
        self.assertEqual(got[str(paths["inside"])], ("ok", 0))
        self.assertEqual(got[str(paths["kettle"])], ("ok", 0))
        for name in ("outside", "via_symlink", "dotdot", "sibling_of_root", "home_rc"):
            with self.subTest(escape=name):
                self.assertDenied(got[str(paths[name])])
        self.assertFalse((outside / "o.txt").exists())
        self.assertFalse((outside / "s.txt").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_files_inside_the_root_that_run_code_later_are_denied(self):
        (self.root / ".git" / "hooks").mkdir(parents=True)
        (self.root / ".vscode").mkdir()
        paths = {
            "head": self.root / ".git" / "HEAD",
            "hook": self.root / ".git" / "hooks" / "pre-commit",
            "config": self.root / ".git" / "config",
            "envrc": self.root / ".envrc",
            "mcp": self.root / ".mcp.json",
            "vscode": self.root / ".vscode" / "tasks.json",
        }
        got = self.writes(*paths.values())
        self.assertEqual(got[str(paths["head"])], ("ok", 0))
        for name in ("hook", "config", "envrc", "mcp", "vscode"):
            with self.subTest(surface=name):
                self.assertDenied(got[str(paths[name])])

    def test_user_claude_state_is_an_allowlist(self):
        claude = self.home / ".claude"
        enc = sandbox._claude_project_dirs(self.root)[0]
        proj = claude / "projects" / enc
        (proj / "memory").mkdir(parents=True)
        (claude / "todos").mkdir()
        (claude / "hooks").mkdir()
        other = claude / "projects" / "-some-other-project"
        (other / "memory").mkdir(parents=True)
        paths = {
            "session": proj / "sess.jsonl",
            "todos": claude / "todos" / "t.json",
            "state_json": self.home / ".claude.json",
            "state_tmp": self.home / ".claude.json.tmp.123",
            "memory": proj / "memory" / "MEMORY.md",
            "settings": claude / "settings.json",
            "claude_md": claude / "CLAUDE.md",
            "hook": claude / "hooks" / "h.sh",
            "other_project": other / "sess.jsonl",
            "other_memory": other / "memory" / "m.md",
            "history": claude / "history.jsonl",
        }
        got = self.writes(*paths.values())
        for name in ("session", "todos", "state_json", "state_tmp", "history"):
            with self.subTest(allowed=name):
                self.assertEqual(got[str(paths[name])], ("ok", 0))
        for name in ("memory", "settings", "claude_md", "hook", "other_project", "other_memory"):
            with self.subTest(denied=name):
                self.assertDenied(got[str(paths[name])])

    def test_kettle_cache_token_file_is_unreadable_and_the_cache_unwritable(self):
        cache = self.home / ".cache" / "kettle"
        cache.mkdir(parents=True)
        (cache / "server.json").write_text('{"token": "secret"}')
        (cache / "watch-health.json").write_text("{}")
        code = (
            "import sys\n"
            "for p in sys.argv[1:]:\n"
            "    try:\n"
            "        open(p).read(); print('read', p, sep='\\t')\n"
            "    except OSError as e:\n"
            "        print('denied', p, sep='\\t')\n"
        )
        res, _ = self.run_fenced([sys.executable, "-c", code, str(cache / "server.json"),
                                  str(cache / "watch-health.json")])
        states = {}
        for line in res.stdout.splitlines():
            state, p = line.split("\t")
            states[p] = state
        self.assertEqual(states[str(cache / "server.json")], "denied")
        self.assertEqual(states[str(cache / "watch-health.json")], "read")
        got = self.writes(cache / "server.json", cache / "watch-health.json", cache / "new.json")
        for p in got.values():
            self.assertDenied(p)
        self.assertEqual((cache / "server.json").read_text(), '{"token": "secret"}')

    def test_env_is_scrubbed_and_tmpdir_is_per_turn_inside_the_root(self):
        env = dict(os.environ, SSH_AUTH_SOCK="/tmp/agent.sock", SSH_AGENT_PID="7",
                   DYLD_LIBRARY_PATH="/nonexistent", TMPDIR="/tmp")
        code = (
            "import os, tempfile\n"
            "print('ssh', 'SSH_AUTH_SOCK' in os.environ or 'SSH_AGENT_PID' in os.environ)\n"
            "print('dyld', any(k.startswith('DYLD_') for k in os.environ))\n"
            "print('tmpdir', tempfile.gettempdir())\n"
            "with tempfile.NamedTemporaryFile() as f:\n"
            "    print('tmpfile', f.name)\n"
            "try:\n"
            "    open('/tmp/kettle-sandbox-test-escape', 'w')\n"
            "    print('slash_tmp', 'written')\n"
            "except OSError:\n"
            "    print('slash_tmp', 'denied')\n"
        )
        res, turn = self.run_fenced([sys.executable, "-c", code], env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = dict(line.split(" ", 1) for line in res.stdout.splitlines())
        self.assertEqual(got["ssh"], "False")
        self.assertEqual(got["dyld"], "False")
        self.assertEqual(got["slash_tmp"], "denied")
        tmp = Path(turn.tmpdir)
        self.assertTrue(tmp.is_dir())
        self.assertEqual(tmp.parent, self.tmp_dir())
        self.assertEqual(Path(got["tmpdir"]).resolve(), tmp.resolve())
        self.assertTrue(got["tmpfile"].startswith(str(tmp)) or
                        Path(got["tmpfile"]).resolve().is_relative_to(tmp.resolve()))
        # a second turn gets its own folder
        _, turn2 = self.run_fenced([sys.executable, "-c", "pass"], env=env)
        self.assertNotEqual(turn.tmpdir, turn2.tmpdir)

    def test_hardlink_to_an_outside_file_does_not_modify_it(self):
        if "file-link" in sandbox.fence_gaps():
            self.skipTest("known gap: this Darwin rejects (deny file-link)")
        outside = self.base / "outside"
        outside.mkdir()
        victim = outside / "victim.txt"
        victim.write_text("original")
        link = self.root / "z"
        code = (
            "import os, sys\n"
            "try:\n"
            "    os.link(sys.argv[1], sys.argv[2]); print('linked')\n"
            "    open(sys.argv[2], 'w').write('changed')\n"
            "except OSError as e:\n"
            "    print('denied', e.errno)\n"
        )
        res, _ = self.run_fenced([sys.executable, "-c", code, str(victim), str(link)])
        self.assertEqual(victim.read_text(), "original", res.stdout)
        self.assertTrue(res.stdout.startswith("denied"), res.stdout)

    def test_loopback_port_deny_blocks_connect_on_a_port_of_our_own(self):
        probe_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(probe_listener.close)
        probe_listener.bind(("127.0.0.1", 0))   # an ephemeral port: never Kettle's 4242
        probe_listener.listen(4)
        port = probe_listener.getsockname()[1]
        if port == sandbox.DEFAULT_PORT:
            self.skipTest("ephemeral port collided with the default Kettle port")
        rules = sandbox._optional_rules([port])
        name = f"loopback-{port}"
        if not sandbox._rule_supported(rules[name]):
            self.skipTest("known gap: this Darwin rejects the loopback deny rule")
        code = (
            "import socket, sys\n"
            "s = socket.socket()\n"
            "s.settimeout(5)\n"
            "try:\n"
            "    s.connect(('127.0.0.1', int(sys.argv[1]))); print('connected')\n"
            "except OSError as e:\n"
            "    print('denied')\n"
        )

        def run(optional):
            prof = sandbox.build_seatbelt_profile(self.root, "claude", optional=optional)
            return subprocess.run(
                [sandbox.SANDBOX_EXEC, "-p", prof, sys.executable, "-c", code, str(port)],
                capture_output=True, text=True, timeout=30).stdout.strip()

        self.assertEqual(run({}), "connected")                    # control: the port is open
        self.assertEqual(run({name: rules[name]}), "denied")

    def test_the_whole_profile_compiles_for_every_provider(self):
        for provider in ("claude", "cli", "grok", "chatgpt", "codex", "gemini"):
            with self.subTest(provider=provider):
                prof = sandbox.build_seatbelt_profile(
                    self.root, provider,
                    optional=sandbox._supported_optional(sandbox.live_server_ports()))
                res = subprocess.run([sandbox.SANDBOX_EXEC, "-p", prof, "/usr/bin/true"],
                                     capture_output=True, text=True, timeout=30)
                self.assertEqual(res.returncode, 0, res.stderr)


class _FakeProc:
    def __init__(self):
        self.stdout = io.StringIO("")
        self.returncode = 0

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0

    def kill(self):
        pass


class SpawnSiteTests(_Base):
    """Every curator spawn site wraps AFTER isolate_turn, or the turn refuses."""

    def spawn(self, rt, **kw):
        with patch("kettle.runtime.subprocess.Popen", return_value=_FakeProc()) as popen:
            events = list(rt.spawn("hi", cwd=str(self.root), **kw))
        return popen, events

    def enabled_runtime(self, provider="claude"):
        return runtime.Runtime("claude", self.base / "sessions", provider=provider,
                               settings=ENABLED)

    def test_runtime_spawn_runs_wrapped_with_a_scrubbed_env(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "_supported_optional", return_value={}), \
                patch.dict(os.environ, {"SSH_AUTH_SOCK": "/tmp/agent.sock",
                                        "DYLD_INSERT_LIBRARIES": "/x"}):
            popen, _ = self.spawn(self.enabled_runtime())
        popen.assert_called_once()
        argv = popen.call_args.args[0]
        env = popen.call_args.kwargs["env"]
        self.assertEqual(argv[:2], [sandbox.SANDBOX_EXEC, "-p"])
        self.assertIn("claude", argv)
        self.assertNotIn("SSH_AUTH_SOCK", env)
        self.assertNotIn("DYLD_INSERT_LIBRARIES", env)
        self.assertTrue(env["TMPDIR"].startswith(str(self.tmp_dir())))

    def test_runtime_spawn_refuses_without_starting_a_process(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=False):
            popen, events = self.spawn(self.enabled_runtime())
        popen.assert_not_called()
        self.assertEqual(events[0]["t"], "error")
        self.assertIn("[sandbox refusal]", events[0]["s"])
        self.assertEqual(events[-1]["t"], "done")

    def test_runtime_spawn_refuses_a_root_that_would_cover_home(self):
        rt = self.enabled_runtime()
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch("kettle.runtime.subprocess.Popen") as popen:
            events = list(rt.spawn("hi", cwd=str(self.home)))
        popen.assert_not_called()
        self.assertIn("[sandbox refusal]", events[0]["s"])

    def test_runtime_spawn_disabled_is_unchanged(self):
        rt = runtime.Runtime("claude", self.base / "sessions", settings={})
        popen, _ = self.spawn(rt)
        argv = popen.call_args.args[0]
        self.assertNotEqual(Path(argv[0]).name, "sandbox-exec")
        self.assertEqual(popen.call_args.kwargs["env"].get("SSH_AUTH_SOCK"),
                         os.environ.get("SSH_AUTH_SOCK"))

    def test_gemini_is_wrapped_after_isolation_with_its_own_workspace(self):
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "_supported_optional", return_value={}):
            popen, _ = self.spawn(self.enabled_runtime("gemini"))
        argv = popen.call_args.args[0]
        spawn_cwd = Path(popen.call_args.kwargs["cwd"])
        self.assertNotEqual(spawn_cwd, self.root)            # isolate_turn moved it
        self.assertEqual(argv[0], sandbox.SANDBOX_EXEC)
        self.assertIn("--include-directories", argv)         # isolate_turn's argv edit survived
        self.assertIn(f'(allow file-write* (subpath "{spawn_cwd.resolve()}"))', argv[2])
        self.assertNotIn(f'(subpath "{self.home}/.cache/kettle")', argv[2])

    def test_chatgpt_keeps_the_prompt_last_under_the_wrapper(self):
        rt = runtime.Runtime("codex", self.base / "sessions", provider="chatgpt",
                             settings=ENABLED)
        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "_supported_optional", return_value={}), \
                patch("kettle.runtime.subprocess.Popen", return_value=_FakeProc()) as popen:
            list(rt.spawn("the-prompt", cwd=str(self.root)))
        argv = popen.call_args.args[0]
        self.assertEqual(argv[0], sandbox.SANDBOX_EXEC)
        self.assertEqual(argv[-1], "the-prompt")
        self.assertTrue(any(str(a).startswith("projects=") for a in argv))


class WatchSpawnTests(unittest.TestCase):
    """kettle_watch's intake pass: same gate, same refusal."""

    def test_load_settings_reads_the_registry_path_not_the_package_dir(self):
        # Regression: _load_settings read SCRIPT_DIR/"settings.json" (the package
        # dir), so a real install's watcher saw {} and spawned silently unfenced.
        reg = Path(tempfile.mkdtemp()) / "settings.json"
        reg.write_text(json.dumps({"curator": {"sandbox": {"enabled": True}}}))
        with patch.object(w, "SETTINGS_PATH", reg):
            self.assertTrue(sandbox.is_sandbox_enabled(w._load_settings()))
        missing = reg.parent / "absent.json"
        with patch.object(w, "SETTINGS_PATH", missing):
            self.assertFalse(sandbox.is_sandbox_enabled(w._load_settings()))

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name).resolve() / "project"
        watch = self.root / "incoming"
        watch.mkdir(parents=True)
        (watch / "Request One.eml").write_text("Please reply")
        runtime_dir = self.root / ".kettle" / "runtime"
        runtime_dir.mkdir(parents=True)
        (runtime_dir / "queue.json").write_text(json.dumps({"entries": [{"id": "request-one"}]}))
        self.proj = {"id": "inbox", "name": "Inbox", "root": str(self.root),
                     "intake": {"watch": "incoming", "responses": "responses"}}

    def test_intake_turn_is_wrapped_and_env_scrubbed(self):
        calls = []

        def run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return SimpleNamespace(returncode=0, stderr="")

        with patch.object(sandbox, "is_seatbelt_available", return_value=True), \
                patch.object(sandbox, "_supported_optional", return_value={}), \
                patch.dict(os.environ, {"SSH_AUTH_SOCK": "/tmp/agent.sock"}), \
                patch.object(w.subprocess, "run", side_effect=run):
            count = w.intake_pass(self.proj, {}, ENABLED)
        self.assertEqual(count, 1)
        cmd, kwargs = calls[0]
        self.assertEqual(cmd[:2], [sandbox.SANDBOX_EXEC, "-p"])
        self.assertNotIn("SSH_AUTH_SOCK", kwargs["env"])
        self.assertTrue(kwargs["env"]["TMPDIR"].startswith(
            str(self.root / ".kettle" / "runtime" / "tmp")))

    def test_intake_refusal_runs_nothing_and_leaves_the_item_unseen(self):
        health = []
        state = {}
        with patch.object(sandbox, "is_seatbelt_available", return_value=False), \
                patch.object(w.subprocess, "run") as run, \
                patch.object(w, "log_health", side_effect=lambda *a, **k: health.append((a, k))):
            count = w.intake_pass(self.proj, state, ENABLED)
        run.assert_not_called()
        self.assertEqual(count, 0)
        self.assertEqual(state["intake_seen"], [])
        self.assertEqual(health[0][1]["status"], "error")
        self.assertIn("refused by sandbox", health[0][1]["error_msg"])


if __name__ == "__main__":
    unittest.main()
