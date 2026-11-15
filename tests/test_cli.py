#!/usr/bin/env python3
"""Tests for the serverless CLI viewport.

Stdlib unittest fixtures only. Like test_server.py, this module redirects server globals
into a tempdir and must run serially.
"""

from __future__ import annotations

import http.server
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import kettle.cli as cli
import kettle.server as server


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kettle-cli-"))
        self.registry = self.tmp / "projects.json"
        self.registry.write_text('{"projects": []}')
        self.settings = self.tmp / "settings.json"
        self._cwd = Path.cwd()
        self._saved = {name: getattr(server, name) for name in (
            "PROJECTS_PATH", "SETTINGS_PATH", "BASE_ALLOWED_ROOTS", "HOME", "CLAUDE",
        )}
        server.PROJECTS_PATH = self.registry
        server.SETTINGS_PATH = self.settings
        server.BASE_ALLOWED_ROOTS = [self.tmp]
        server.HOME = self.tmp
        server.CLAUDE = "claude-test"

    def tearDown(self):
        os.chdir(self._cwd)
        for name, value in self._saved.items():
            setattr(server, name, value)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def register(self, name="Desk"):
        root = self.tmp / name.lower().replace(" ", "-")
        root.mkdir()
        return server.register_project(name, str(root))

    def test_command_names_is_the_single_source_for_the_routing_table(self):
        """cli.command_names() is what kettle_main derives CLI_CMDS from — regression
        guard for the argparse tree itself, independent of kettle_main's tests."""
        names = cli.command_names()
        self.assertIn("migrate", names)
        for expected in (
            "projects", "add", "init", "found", "queue", "open", "edit", "themes",
            "lineage", "bind", "chat", "doctor", "sweep-status", "sweep-close",
            "sweep-archive", "refresh-briefs", "egress", "egress-status",
        ):
            self.assertIn(expected, names)

    def test_projects_add_and_list(self):
        code0, out0, _ = self.run_cli(["projects"])
        self.assertEqual(code0, 0)
        self.assertIn("no desks registered", out0)

        root = self.tmp / "notes"
        root.mkdir()
        code1, out1, err1 = self.run_cli(
            ["add", str(root), "--name", "My Notes", "--note", "Reading notes — flag stale ones."])
        self.assertEqual((code1, err1), (0, ""))
        self.assertIn("registered [my_notes]", out1)
        self.assertTrue((root / ".kettle" / "runtime" / "queue.json").is_file())
        self.assertEqual(
            server.load_session(server.get_project("my_notes"))["founding_note"],
            "Reading notes — flag stale ones.",
        )

        code2, out2, _ = self.run_cli(["projects"])
        self.assertEqual(code2, 0)
        self.assertIn("my_notes", out2)
        self.assertIn(str(root), out2)

    def test_add_requires_founding_sentence_non_interactively(self):
        root = self.tmp / "noteless"
        root.mkdir()
        code, out, err = self.run_cli(["add", str(root), "--name", "Noteless"])
        self.assertEqual(code, 2)
        self.assertIn("founding sentence", err)
        self.assertFalse((root / ".kettle").exists())

    def test_init_registers_current_directory(self):
        root = self.tmp / "current-project"
        root.mkdir()
        os.chdir(root)
        code, out, err = self.run_cli(
            ["init", "--name", "Current Project", "--note", "This working folder."])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("registered [current_project]", out)
        self.assertEqual(server.project_root(server.get_project("current_project")).resolve(),
                         root.resolve())

    def test_queue_renders_entries(self):
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("draft")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{
                "id": "draft", "title": "Read draft", "path": str(target),
                "status": "pending", "ask": "Approve it", "brief": "Read closely.",
            }],
        }))
        code, out, _ = self.run_cli(["queue", proj["id"]])
        self.assertEqual(code, 0)
        self.assertIn("[draft] Read draft", out)
        self.assertIn("ask:   Approve it", out)
        self.assertIn("brief: Read closely.", out)

    def test_themes_lists_marquee_kettle(self):
        code, out, err = self.run_cli(["themes"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("kettle", out)
        self.assertIn("marquee", out.lower() + out)  # header or marker
        self.assertIn("default", out)

    def test_open_uses_builtin_editor(self):
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("hello")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{
                "id": "draft", "title": "Draft", "path": str(target),
                "status": "pending", "brief": "Check it", "ask": "ok?",
            }],
        }))
        with mock.patch("kettle.tui_editor.edit_file", return_value=0) as edit:
            code, out, err = self.run_cli(["open", proj["id"], "draft"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("built-in editor", out)
        edit.assert_called_once()
        self.assertEqual(Path(edit.call_args.args[0]), target)

    def test_open_external_uses_editor_env(self):
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("hello")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{"id": "draft", "path": str(target), "status": "pending"}],
        }))
        with mock.patch.dict(os.environ, {"EDITOR": "true"}), \
                mock.patch("kettle.cli.subprocess.call", return_value=0) as call:
            code, out, _ = self.run_cli(["open", proj["id"], "draft", "--external"])
        self.assertEqual(code, 0)
        self.assertIn("opening", out)
        call.assert_called_once()
        self.assertEqual(call.call_args.args[0][0], "true")

    def test_edit_alias_and_tty_fallback(self):
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("hello")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{"id": "draft", "path": str(target), "status": "pending"}],
        }))
        # edit_file returns 3 → no tty → external fallback
        with mock.patch("kettle.tui_editor.edit_file", return_value=3), \
                mock.patch("kettle.cli.subprocess.call", return_value=0) as call:
            code, out, err = self.run_cli(["edit", proj["id"], "draft"])
        self.assertEqual(code, 0)
        self.assertIn("no tty", err)
        call.assert_called_once()

    def test_egress_and_status(self):
        proj = self.register()
        code, out, err = self.run_cli([
            "egress", proj["id"], "--kind", "handoff", "--topic", "Next desk",
            "--body", "Carry this context.",
        ])
        self.assertEqual((code, err), (0, ""))
        staged = json.loads(out)
        self.assertEqual(staged["status"], "staged")
        self.assertTrue(Path(staged["path"]).is_file())

        code2, out2, _ = self.run_cli(["egress-status", proj["id"]])
        self.assertEqual(code2, 0)
        status = json.loads(out2)
        self.assertEqual(status["project"], proj["id"])
        self.assertEqual(len(status["staged"]), 1)

    def test_found_hands_provider_built_cmd_to_runtime(self):
        proj = self.register()
        captured = []

        class FakeRuntime:
            def __init__(self, command, sessions_dir, provider="claude", **_kwargs):
                captured.append({"command": command, "sessions_dir": Path(sessions_dir),
                                 "provider": provider})

            def spawn(self, prompt, **kwargs):
                captured[-1].update(prompt=prompt, **kwargs)
                yield {"t": "model", "session": "sid-cli"}
                yield {"t": "done", "usage": {}, "cost": 0}

        with mock.patch.object(cli.runtime, "Runtime", FakeRuntime):
            code, out, _ = self.run_cli(["found", proj["id"], "--model", "opus"])
        # the fake curator filed nothing: not founded is a failure exit, not a shrug
        self.assertEqual(code, 1)
        self.assertIn("not yet founded", out)
        call = captured[0]
        # Provider resolved from settings (default claude); the full argv is single-sourced
        # through build_turn_cmd and handed to spawn as cmd=, not extra=.
        self.assertEqual(call["provider"], "claude")
        self.assertEqual(call["role"], "found")
        self.assertEqual(Path(call["cwd"]).resolve(), Path(proj["root"]).resolve())
        cmd = call["cmd"]
        self.assertEqual(cmd[0], server.agent_bin())
        self.assertIn("--model", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "opus")
        self.assertIn("--name", cmd)                      # first turn names the session
        self.assertIn("--permission-mode", cmd)           # sweep tier is write-armed
        self.assertIn("acceptEdits", cmd)

    def test_found_prompt_matches_the_server_route_and_quotes_the_founding_sentence(self):
        proj = self.register()
        sentence = "Letters from the archive — flag anything undated."
        server.save_session(proj, founding_note=sentence)
        captured = []

        class FakeRuntime:
            def __init__(self, *a, **k):
                pass

            def spawn(self, prompt, **kwargs):
                captured.append(prompt)
                desk = server.desk_dir(proj)
                (desk / "PROJECT.md").write_text("## Your Words\n" + sentence + "\n")
                server.atomic_write(server.queue_path(proj), json.dumps({"entries": [
                    {"id": "a", "path": str(Path(proj["root"]) / "a.md"), "status": "pending"}]}))
                yield {"t": "done", "usage": {}, "cost": 0}

        with mock.patch.object(cli.runtime, "Runtime", FakeRuntime):
            code, out, _ = self.run_cli(["found", proj["id"]])
        self.assertEqual(code, 0)
        self.assertIn("✓ founded", out)
        prompt = captured[0]
        self.assertTrue(prompt.startswith("THE USER'S FOUNDING SENTENCE"))
        self.assertIn(sentence, prompt)
        self.assertEqual(prompt, server.build_found_prompt(proj, session_id=None))

    def test_found_refuses_an_already_founded_desk_without_spawning(self):
        proj = self.register()
        server.save_session(proj, status="founded")
        with mock.patch.object(cli.runtime, "Runtime",
                               side_effect=AssertionError("must not spawn")):
            code, out, _ = self.run_cli(["found", proj["id"]])
        self.assertEqual(code, 0)
        self.assertIn("already founded", out)

    def test_chat_hands_context_and_tool_tier_to_runtime(self):
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("draft")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{
                "id": "draft", "path": str(target), "status": "pending",
                "brief": "Assess structure", "ask": "Recommend edits",
            }],
        }))
        captured = []

        class FakeRuntime:
            def __init__(self, command, sessions_dir, provider="claude", **_kwargs):
                captured.append({"command": command, "sessions_dir": Path(sessions_dir),
                                 "provider": provider})

            def spawn(self, prompt, **kwargs):
                captured[-1].update(prompt=prompt, **kwargs)
                yield {"t": "model", "session": "sid-chat"}
                yield {"t": "done", "usage": {}, "cost": 0}

        answers = iter(["hello", ":q"])
        with mock.patch.object(cli.runtime, "Runtime", FakeRuntime), \
                mock.patch("builtins.input", side_effect=lambda _prompt="": next(answers)):
            code, _, _ = self.run_cli(["chat", proj["id"], "draft", "--model", "sonnet"])
        self.assertEqual(code, 0)
        call = captured[0]
        self.assertEqual(call["role"], "chat")
        self.assertEqual(call["provider"], "claude")
        self.assertIn("[Active file:", call["prompt"])
        self.assertIn("Assess structure", call["prompt"])
        cmd = call["cmd"]
        self.assertIn("--append-system-prompt", cmd)
        self.assertIn("--name", cmd)
        self.assertIn("--model", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "sonnet")

    def test_chat_builds_grok_argv_when_provider_is_grok(self):
        """Gate for brief 03: a grok curator config makes `kettle chat` build Grok
        dialect argv (no Claude hardcoding), single-sourced through build_turn_cmd."""
        self.settings.write_text(json.dumps({
            "curator": {
                "provider": "grok",
                "command": "grok",
                "models": {"setup": "grok-4.5", "chat": "grok-4.5"},
            },
        }))
        proj = self.register()
        target = Path(proj["root"]) / "draft.md"
        target.write_text("draft")
        server.atomic_write(server.queue_path(proj), json.dumps({
            "curated": "test",
            "entries": [{
                "id": "draft", "path": str(target), "status": "pending",
                "brief": "Assess structure", "ask": "Recommend edits",
            }],
        }))
        captured = []

        class FakeRuntime:
            def __init__(self, command, sessions_dir, provider="claude", **_kwargs):
                captured.append({"command": command, "sessions_dir": Path(sessions_dir),
                                 "provider": provider})

            def spawn(self, prompt, **kwargs):
                captured[-1].update(prompt=prompt, **kwargs)
                yield {"t": "model", "session": "sid-grok"}
                yield {"t": "done", "usage": {}, "cost": 0}

        answers = iter(["hello", ":q"])
        with mock.patch.object(cli.runtime, "Runtime", FakeRuntime), \
                mock.patch("builtins.input", side_effect=lambda _prompt="": next(answers)):
            code, _, _ = self.run_cli(["chat", proj["id"], "draft"])
        self.assertEqual(code, 0)
        call = captured[0]
        self.assertEqual(call["provider"], "grok")
        cmd = call["cmd"]
        # Grok dialect: streaming-json, --rules (not --append-system-prompt), --allow
        # Bash (not Claude's --allowedTools), no --name, and the grok model.
        self.assertIn("streaming-json", cmd)
        self.assertNotIn("--verbose", cmd)
        self.assertIn("--rules", cmd)
        self.assertNotIn("--append-system-prompt", cmd)
        self.assertIn("--allow", cmd)
        self.assertNotIn("--allowedTools", cmd)
        self.assertNotIn("--name", cmd)
        self.assertIn("grok-4.5", cmd)

    def test_install_doctor_flags_path_strays(self):
        """Doctor catches two different installs answering to `kettle`."""
        canon = Path("/tmp/fake-venv/bin/kettle")
        rows = cli.install_doctor_checks(
            path_hits=[
                Path("/opt/homebrew/bin/kettle"),
                Path("/Users/me/.local/bin/kettle"),
            ],
            package_modules=["kettle", "kettle.cli", "kettle.server"],
            canonical=canon,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertIn("python-version", by_name)
        self.assertIn("package-version", by_name)
        self.assertFalse(by_name["kettle-on-path"]["ok"])
        self.assertFalse(by_name["kettle-path-extras"]["ok"])
        self.assertIn("extra on PATH", by_name["kettle-path-extras"]["detail"])

    def test_install_doctor_asks_one_question_about_the_package(self):
        """The three module-mapping rows collapsed into one: does it import, and is
        its data there? A stale top_level.txt is not a finding if the product loads."""
        rows = cli.install_doctor_checks(
            path_hits=[cli.CANONICAL_KETTLE],
            package_modules=["kettle", "kettle.cli", "kettle.server"],
            top_level=["cli", "server"],  # flat leftovers; irrelevant now
            canonical=cli.CANONICAL_KETTLE,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["package-import"]["ok"])
        self.assertIn("data at", by_name["package-import"]["detail"])
        for retired in ("py-modules-list", "install-mapping", "py-modules-importable"):
            self.assertNotIn(retired, by_name)

    def test_install_doctor_flags_a_package_that_cannot_import(self):
        rows = cli.install_doctor_checks(
            path_hits=[cli.CANONICAL_KETTLE],
            package_modules=["kettle", "kettle.no_such_module"],
            canonical=cli.CANONICAL_KETTLE,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertFalse(by_name["package-import"]["ok"])
        self.assertIn("kettle.no_such_module", by_name["package-import"]["detail"])

    def test_install_doctor_in_the_standalone_binary(self):
        """The binary has no site-packages to inspect: doctor says so instead of
        reporting an interpreter the user never installed."""
        with mock.patch.object(cli, "_is_frozen", return_value=True):
            rows = cli.install_doctor_checks(
                path_hits=[Path("/usr/local/bin/kettle")],
                package_modules=["kettle"],
                canonical=cli.CANONICAL_KETTLE,
            )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["package-import"]["ok"])
        self.assertIn("bundled package", by_name["package-import"]["detail"])
        self.assertIn("bundled in the binary", by_name["python-version"]["detail"])
        self.assertIn("standalone binary", by_name["package-version"]["detail"])

    def test_install_doctor_invoked_binary_not_on_path_is_ok(self):
        """The clone README runs `.venv/bin/kettle doctor` with nothing named kettle on PATH."""
        invoked = Path("/tmp/kettle-stranger/.venv/bin/kettle")
        with mock.patch.object(cli, "_invoked_kettle", return_value=invoked):
            rows = cli.install_doctor_checks(
                path_hits=[],
                package_modules=["kettle", "kettle.cli", "kettle.server"],
                canonical=cli.CANONICAL_KETTLE,
            )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["kettle-on-path"]["ok"])
        self.assertIn("not on PATH", by_name["kettle-on-path"]["detail"])
        self.assertIn(str(invoked), by_name["kettle-on-path"]["detail"])
        self.assertTrue(by_name["kettle-path-extras"]["ok"])

    def test_install_doctor_single_noncanonical_kettle_is_ok(self):
        """README.md / CONTRIBUTING.md both walk a contributor through a plain `.venv`,
        not ~/.kettle-venv. A single, cleanly-resolving `kettle` on PATH must not FAIL
        doctor just for living outside the canonical venv — only genuinely conflicting
        installs (multiple distinct targets on PATH) should."""
        rows = cli.install_doctor_checks(
            path_hits=[Path("/Users/me/project/.venv/bin/kettle")],
            package_modules=["kettle", "kettle.cli", "kettle.server"],
            top_level=["kettle"],
            canonical=cli.CANONICAL_KETTLE,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["kettle-on-path"]["ok"])
        self.assertIn("canonical is", by_name["kettle-on-path"]["detail"])
        self.assertTrue(by_name["kettle-path-extras"]["ok"])

    def test_install_doctor_extras_resolving_to_same_install_are_ok(self):
        """Two PATH entries that both resolve to the same real binary (e.g. a symlink
        alias) are not a conflict — only *different* resolved targets are."""
        with tempfile.TemporaryDirectory() as td:
            real = Path(td) / "kettle"
            real.write_text("#!/bin/sh\n")
            real.chmod(0o755)
            alias = Path(td) / "kettle-alias"
            alias.symlink_to(real)
            rows = cli.install_doctor_checks(
                path_hits=[real, alias],
                package_modules=["kettle", "kettle.cli", "kettle.server"],
                top_level=["kettle"],
                canonical=cli.CANONICAL_KETTLE,
            )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["kettle-on-path"]["ok"])
        self.assertTrue(by_name["kettle-path-extras"]["ok"])

    def test_install_doctor_green_when_one_install_loads(self):
        modules = cli._package_modules()
        self.assertIn("kettle.egress", modules)
        rows = cli.install_doctor_checks(
            path_hits=[cli.CANONICAL_KETTLE],
            package_modules=modules,
            canonical=cli.CANONICAL_KETTLE,
        )
        self.assertTrue(all(r["ok"] for r in rows), rows)
        code, out, err = self.run_cli(["doctor"])
        # Live PATH may have strays — command must run and print a table either way.
        self.assertIn(code, (0, 1))
        self.assertEqual(err, "")
        self.assertIn("kettle-on-path", out)
        self.assertIn("package-import", out)
        self.assertIn("provider-cli", out)
        self.assertIn("registry", out)
        self.assertIn("desk-integrity", out)
        self.assertIn("server-reachable", out)

    def test_desk_doctor_flags_corrupt_registry_and_queue(self):
        """Broken scratch registry / queue.json turn the matching doctor rows red."""
        bad_reg = self.tmp / "broken-projects.json"
        bad_reg.write_text("{not-json", encoding="utf-8")
        rows = cli.desk_doctor_checks(
            registry_path=bad_reg,
            registry_data=None,
            registry_error="invalid JSON: Expecting property name",
        )
        by_name = {r["name"]: r for r in rows}
        self.assertFalse(by_name["registry"]["ok"])
        self.assertIn("INSTALL.md", by_name["registry"]["docs"])

        root = self.tmp / "scratch-desk"
        root.mkdir()
        desk = root / ".kettle"
        (desk / "runtime").mkdir(parents=True)
        (desk / "runtime" / "queue.json").write_text("not-json", encoding="utf-8")
        proj = {"id": "scratch", "name": "Scratch", "root": str(root)}
        rows2 = cli.desk_doctor_checks(
            projects=[proj],
            registry_path=self.registry,
            registry_data={"projects": [proj]},
            registry_error=None,
        )
        by2 = {r["name"]: r for r in rows2}
        self.assertTrue(by2["registry"]["ok"])
        self.assertFalse(by2["desk-integrity"]["ok"])
        self.assertIn("queue.json", by2["desk-integrity"]["detail"])
        self.assertIn("ARCHITECTURE.md", by2["desk-integrity"]["docs"])

    def test_desk_doctor_legacy_hint_and_split_failure(self):
        legacy_root = self.tmp / "legacy-only"
        legacy_root.mkdir()
        (legacy_root / ".setsweep" / "runtime").mkdir(parents=True)
        (legacy_root / ".setsweep" / "runtime" / "queue.json").write_text(
            json.dumps({"entries": []}), encoding="utf-8",
        )
        legacy_proj = {"id": "legacy", "name": "Legacy", "root": str(legacy_root)}
        rows = cli.desk_doctor_checks(
            projects=[legacy_proj],
            registry_path=self.registry,
            registry_data={"projects": [legacy_proj]},
            registry_error=None,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["desk-integrity"]["ok"])
        self.assertTrue(by_name["legacy-migration"]["ok"])
        self.assertTrue(by_name["legacy-migration"]["hint"])
        self.assertIn(".setsweep", by_name["legacy-migration"]["detail"])
        hint_text, hint_code = cli.format_doctor(rows)
        self.assertEqual(hint_code, 0)
        self.assertIn("hint  legacy-migration", hint_text)
        self.assertIn("→ INSTALL.md", hint_text)
        self.assertNotIn("all checks green", hint_text)
        clean = [dict(r) for r in rows if r["name"] != "legacy-migration"]
        clean.append({
            "name": "legacy-migration",
            "ok": True,
            "detail": "no legacy .setsweep/ desks in registry",
        })
        clean_text, clean_code = cli.format_doctor(clean)
        self.assertEqual(clean_code, 0)
        self.assertIn("ok    legacy-migration", clean_text)
        self.assertIn("all checks green", clean_text)

        split_root = self.tmp / "split-desk"
        split_root.mkdir()
        for name in (".kettle", ".setsweep"):
            (split_root / name / "runtime").mkdir(parents=True)
            (split_root / name / "runtime" / "queue.json").write_text(
                json.dumps({"entries": []}), encoding="utf-8",
            )
        split_proj = {"id": "split", "name": "Split", "root": str(split_root)}
        rows2 = cli.desk_doctor_checks(
            projects=[split_proj],
            registry_path=self.registry,
            registry_data={"projects": [split_proj]},
            registry_error=None,
        )
        by2 = {r["name"]: r for r in rows2}
        self.assertFalse(by2["legacy-migration"]["ok"])
        self.assertIn("split risk", by2["legacy-migration"]["detail"])

    def test_runtime_doctor_flags_missing_provider_and_dead_server(self):
        """Missing curator CLI and stale discovery both fail with docs pointers."""
        rows = cli.runtime_doctor_checks(
            settings={"curator": {"provider": "grok", "command": "grok-not-installed-xyz"}},
            provider_ready={
                "id": "grok",
                "label": "Grok Build CLI",
                "command": "grok-not-installed-xyz",
                "command_resolved": "grok-not-installed-xyz",
                "command_exists": False,
            },
            discovery=None,
            discovery_error=None,
            ping=None,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertFalse(by_name["provider-cli"]["ok"])
        self.assertIn("not on PATH", by_name["provider-cli"]["detail"])
        self.assertIn("INSTALL.md", by_name["provider-cli"]["docs"])
        self.assertTrue(by_name["server-reachable"]["ok"])  # no discovery → CLI-only ok

        rows2 = cli.runtime_doctor_checks(
            settings={"curator": {"provider": "claude", "command": "claude"}},
            provider_ready={
                "id": "claude",
                "label": "Claude Code",
                "command": "claude",
                "command_resolved": "/bin/claude",
                "command_exists": True,
            },
            discovery={"port": 59999, "pid": 1, "url": "http://127.0.0.1:59999/"},
            discovery_error=None,
            ping=None,  # injected dead ping
        )
        by2 = {r["name"]: r for r in rows2}
        self.assertTrue(by2["provider-cli"]["ok"])
        self.assertTrue(by2["runtime-discovery"]["ok"])
        self.assertFalse(by2["server-reachable"]["ok"])
        self.assertIn("stale discovery", by2["server-reachable"]["detail"])
        self.assertIn("ENGINEERING.md", by2["server-reachable"]["docs"])

    def test_runtime_doctor_reaps_stale_discovery_with_dead_pid(self):
        """A discovery record whose pid is dead is stale state, not a failure:
        doctor reports not-running (green) and removes the record."""
        rec = self.tmp / "server.json"
        rec.write_text(json.dumps({"port": 59999, "pid": 99999999}))
        old = server.RUNTIME_PATH
        server.RUNTIME_PATH = rec
        self.addCleanup(setattr, server, "RUNTIME_PATH", old)
        rows = cli.runtime_doctor_checks(
            settings={"curator": {"provider": "claude", "command": "claude"}},
            provider_ready={
                "id": "claude",
                "label": "Claude Code",
                "command": "claude",
                "command_resolved": "/bin/claude",
                "command_exists": True,
            },
            discovery={"port": 59999, "pid": 99999999},   # dead
            discovery_error=None,
            ping=None,                                     # dead ping injected
        )
        by = {r["name"]: r for r in rows}
        self.assertTrue(by["server-reachable"]["ok"])
        self.assertIn("stale record removed", by["server-reachable"]["detail"])
        self.assertFalse(rec.exists())                     # reaped

    def test_doctor_checks_combines_layers_and_exits_nonzero(self):
        modules = cli._py_modules_from_pyproject()
        rows = cli.doctor_checks(
            path_hits=[cli.CANONICAL_KETTLE],
            py_modules=modules,
            top_level=list(modules),
            canonical=cli.CANONICAL_KETTLE,
            projects=[],
            registry_path=self.registry,
            registry_data={"projects": []},
            registry_error=None,
            settings={"curator": {"provider": "claude", "command": "missing-cli-zzz"}},
            provider_ready={
                "id": "claude",
                "label": "Claude Code",
                "command": "missing-cli-zzz",
                "command_resolved": "missing-cli-zzz",
                "command_exists": False,
            },
            discovery={"port": 58888, "pid": 9},
            discovery_error=None,
            ping=None,
        )
        names = [r["name"] for r in rows]
        for expected in (
            "python-version", "package-version", "kettle-on-path",
            "registry", "desk-integrity", "legacy-migration",
            "provider-cli", "runtime-discovery", "server-reachable",
        ):
            self.assertIn(expected, names)
        self.assertTrue(any(not r["ok"] for r in rows))
        with mock.patch.object(cli, "doctor_checks", return_value=rows):
            code, out, err = self.run_cli(["doctor"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("FAIL", out)
        self.assertIn("provider-cli", out)
        self.assertIn("→", out)


class _TokenGatedPingHandler(http.server.BaseHTTPRequestHandler):
    """Stands in for server.py's /api/ping: 403 without X-Kettle-Token, 200 with it —
    the same shape check_request_guards() enforces for every /api/ route."""

    TOKEN = "doctor-test-token"

    def log_message(self, *_a, **_k):  # noqa: D401 — quiet the test run
        pass

    def do_GET(self):
        if self.path != "/api/ping":
            self.send_response(404)
            self.end_headers()
            return
        if self.headers.get("X-Kettle-Token") != self.TOKEN:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b'{"error":"missing or invalid X-Kettle-Token"}')
            return
        body = json.dumps({"app": "kettle", "version": "9.9.9"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class PingTokenTests(unittest.TestCase):
    """Fix: doctor's server-reachable ping must send the discovery token — server.py
    requires X-Kettle-Token on every /api/ route, so an unauthenticated ping against a
    perfectly live server used to read as 'stale discovery?'."""

    @classmethod
    def setUpClass(cls):
        cls.httpd = http.server.HTTPServer(("127.0.0.1", 0), _TokenGatedPingHandler)
        cls.port = cls.httpd.server_address[1]
        assert cls.port != server.DEFAULT_PORT  # never the conventional live port
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def test_ping_localhost_without_token_is_refused(self):
        self.assertIsNone(cli._ping_localhost(self.port))
        self.assertIsNone(cli._ping_localhost(self.port, token="wrong-token"))

    def test_ping_localhost_with_correct_token_succeeds(self):
        payload = cli._ping_localhost(self.port, token=_TokenGatedPingHandler.TOKEN)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["app"], "kettle")
        self.assertEqual(payload["version"], "9.9.9")

    def test_runtime_doctor_checks_authenticates_from_discovery_token(self):
        """runtime_doctor_checks must pull the token out of the already-parsed
        discovery record (the same file that carries the port) rather than probe
        unauthenticated."""
        discovery = {
            "port": self.port,
            "pid": 12345,
            "token": _TokenGatedPingHandler.TOKEN,
            "url": f"http://127.0.0.1:{self.port}/",
        }
        rows = cli.runtime_doctor_checks(
            settings={"curator": {"provider": "claude", "command": "claude"}},
            provider_ready={
                "id": "claude", "label": "Claude Code", "command": "claude",
                "command_resolved": "/bin/claude", "command_exists": True,
            },
            discovery=discovery,
            discovery_error=None,
            ping=...,  # exercise the real _ping_localhost call, not an injected stub
        )
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["server-reachable"]["ok"], by_name["server-reachable"])
        self.assertIn("ok on", by_name["server-reachable"]["detail"])
        self.assertNotIn("stale discovery", by_name["server-reachable"]["detail"])

    def test_runtime_doctor_checks_without_token_reads_stale(self):
        """Regression guard: a discovery record missing/blank token must not silently
        pass — it should read exactly like the old unauthenticated-ping failure."""
        discovery = {"port": self.port, "pid": os.getpid(), "token": ""}
        rows = cli.runtime_doctor_checks(
            settings={"curator": {"provider": "claude", "command": "claude"}},
            provider_ready={
                "id": "claude", "label": "Claude Code", "command": "claude",
                "command_resolved": "/bin/claude", "command_exists": True,
            },
            discovery=discovery,
            discovery_error=None,
            ping=...,
        )
        by_name = {r["name"]: r for r in rows}
        self.assertFalse(by_name["server-reachable"]["ok"])
        self.assertIn("stale discovery", by_name["server-reachable"]["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
