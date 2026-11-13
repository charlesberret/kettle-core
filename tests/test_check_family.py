"""The family checker gates cross-repo contract compatibility and clean trees."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_FAMILY = ROOT / "tools" / "check_family.py"

CONTRACT = "API_VERSION = 0\nDESK_SCHEMA_VERSION = 0\n"
PYPROJECT = '[project]\nname = "kettle"\nversion = "9.9.9"\n'


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")


def _commit_all(root: Path) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "fixture")


def _write_core(root: Path) -> None:
    _init_repo(root)
    (root / "kettle").mkdir()
    (root / "kettle" / "kettle_contract.py").write_text(CONTRACT, encoding="utf-8")
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")


def _write_adapter(
    root: Path,
    *,
    compatibility: dict | None,
    camel_case: bool = False,
) -> None:
    _init_repo(root)
    (root / "package.json").write_text(
        json.dumps({"name": root.name, "version": "1.0.0"}) + "\n",
        encoding="utf-8",
    )
    if compatibility is not None:
        if camel_case:
            data = {
                "apiVersions": compatibility["api_versions"],
                "deskSchemaVersions": compatibility["desk_schema_versions"],
            }
        else:
            data = compatibility
        (root / "kettle-compatibility.json").write_text(
            json.dumps(data) + "\n",
            encoding="utf-8",
        )


class CheckFamilyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.core = self.root / "kettle-core"
        self.desktop = self.root / "kettle-desktop"
        self.vscode = self.root / "kettle-vscode"
        _write_core(self.core)
        _write_adapter(
            self.desktop,
            compatibility={"api_versions": [0], "desk_schema_versions": [0]},
        )
        _write_adapter(
            self.vscode,
            compatibility={"api_versions": [0], "desk_schema_versions": [0]},
        )
        for repo in (self.core, self.desktop, self.vscode):
            _commit_all(repo)

    def _run(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(CHECK_FAMILY),
                "--core", str(self.core),
                "--desktop", str(self.desktop),
                "--vscode", str(self.vscode),
                *extra,
            ],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_compatible_family_exits_zero(self):
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("contracts core(api=0, desk=0)", result.stdout)
        self.assertEqual(result.stdout.count("=> compatible"), 2)
        self.assertNotIn("INCOMPATIBLE", result.stdout)

    def test_compatible_family_accepts_camel_case_metadata(self):
        _write_adapter(
            self.desktop,
            compatibility={"api_versions": [0], "desk_schema_versions": [0]},
            camel_case=True,
        )
        _commit_all(self.desktop)
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("=> compatible"), 2)

    def test_incompatible_viewport_exits_one(self):
        _write_adapter(
            self.desktop,
            compatibility={"api_versions": [1], "desk_schema_versions": [0]},
        )
        _commit_all(self.desktop)
        result = self._run()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPATIBLE", result.stdout)

    def test_undeclared_compatibility_exits_one(self):
        (self.vscode / "kettle-compatibility.json").unlink()
        _commit_all(self.vscode)
        result = self._run()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("UNDECLARED => INCOMPATIBLE", result.stdout)
        self.assertIn("compatibility metadata error", result.stderr)

    def test_missing_checkout_exits_two(self):
        missing = self.root / "kettle-desktop"
        self.assertTrue(missing.is_dir())
        # A directory that exists but is not a git work tree is missing.
        not_a_repo = self.root / "not-a-repo"
        not_a_repo.mkdir()
        result = subprocess.run(
            [
                sys.executable,
                str(CHECK_FAMILY),
                "--core", str(self.core),
                "--desktop", str(not_a_repo),
                "--vscode", str(self.vscode),
            ],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing Kettle Git checkouts", result.stderr)
        self.assertIn(str(not_a_repo), result.stderr)

    def test_dirty_tree_fails_require_clean_but_passes_without(self):
        (self.desktop / "scratch.txt").write_text("dirty\n", encoding="utf-8")
        allowed = self._run()
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertIn("DIRTY", allowed.stdout)

        gated = self._run("--require-clean")
        self.assertEqual(gated.returncode, 1)
        self.assertIn("clean-tree gate failed", gated.stderr)

    def test_untracked_files_hidden_by_git_config_still_fail_require_clean(self):
        _git(self.desktop, "config", "status.showUntrackedFiles", "no")
        (self.desktop / "scratch.txt").write_text("dirty\n", encoding="utf-8")
        result = self._run("--require-clean")
        self.assertEqual(result.returncode, 1)
        self.assertIn("clean-tree gate failed", result.stderr)

    def test_dirty_core_tree_also_fails_require_clean(self):
        (self.core / "scratch.txt").write_text("dirty\n", encoding="utf-8")
        result = self._run("--require-clean")
        self.assertEqual(result.returncode, 1)
        self.assertIn("clean-tree gate failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
