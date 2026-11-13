"""Gate for the contract-integer checker: contract, ping route, and docs agree."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_CONTRACT = ROOT / "tools" / "check_contract.py"

CONTRACT = """\
API_VERSION = 0
DESK_SCHEMA_VERSION = 0


def identity():
    return {
        "version": "0.0.0",
        "api_version": API_VERSION,
        "desk_schema_version": DESK_SCHEMA_VERSION,
    }
"""

SERVER = """\
            elif url.path == "/api/ping":
                self.send_json({
                    "app": "kettle",
                    **kettle_contract.identity(),
                    "pid": 1,
                })
            elif url.path == "/api/projects":
                pass
"""

API_MD = '"api_version": 0,\n"desk_schema_version": 0,\n'


def run_check(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECK_CONTRACT), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def make_tree(
    tmp: Path,
    *,
    contract: str | None = CONTRACT,
    server: str | None = SERVER,
    api_md: str | None = API_MD,
) -> Path:
    """Build a minimal tree: contract file, server.py, and API.md."""
    (tmp / "kettle").mkdir(parents=True)
    if contract is not None:
        (tmp / "kettle" / "kettle_contract.py").write_text(contract, encoding="utf-8")
    if server is not None:
        (tmp / "kettle" / "server.py").write_text(server, encoding="utf-8")
    if api_md is not None:
        (tmp / "API.md").write_text(api_md, encoding="utf-8")
    return tmp


class TestCheckContract(unittest.TestCase):
    def test_repo_tree_passes(self):
        """The live tree's contract integers match its docs and ping route."""
        result = run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK   contract integers API_VERSION=0 DESK_SCHEMA_VERSION=0", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_minimal_fixture_passes(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td))
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_doctored_contract_fails(self):
        """A contract integer the docs don't claim is a mismatch, not an error."""
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), contract=CONTRACT.replace("API_VERSION = 0", "API_VERSION = 7"))
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn('FAIL API.md "api_version"', result.stdout)

    def test_doc_claim_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), api_md='"api_version": 9,\n"desk_schema_version": 0,\n')
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("claims api_version = 9", result.stderr)

    def test_ping_not_single_sourced_fails(self):
        """A ping route that hardcodes the fields can drift silently — fail it."""
        with tempfile.TemporaryDirectory() as td:
            server = SERVER.replace(
                "**kettle_contract.identity(),",
                '"api_version": 0, "desk_schema_version": 0,',
            )
            make_tree(Path(td), server=server)
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("FAIL /api/ping advertises identity()", result.stdout)

    def test_identity_literal_drift_fails(self):
        """identity() must return the constants by name, not copied literals."""
        with tempfile.TemporaryDirectory() as td:
            contract = CONTRACT.replace('"api_version": API_VERSION', '"api_version": 0')
            make_tree(Path(td), contract=contract)
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("FAIL identity() single-source", result.stdout)

    def test_missing_contract_errors(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), contract=None)
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 2)
            self.assertIn("contract error", result.stderr)

    def test_unparseable_contract_errors(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), contract="API_VERSION = 'zero'\n")
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 2)
            self.assertIn("contract error", result.stderr)

    def test_missing_api_md_errors(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), api_md=None)
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 2)
            self.assertIn("API.md error", result.stderr)

    def test_missing_server_errors(self):
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), server=None)
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 2)
            self.assertIn("server error", result.stderr)

    def test_doc_without_claim_fails(self):
        """A doc that states no integer gives the checker nothing to verify."""
        with tempfile.TemporaryDirectory() as td:
            make_tree(Path(td), api_md="# API\n\nThe ping route returns identity.\n")
            result = run_check("--root", td)
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("no 'api_version' integer claim found", result.stderr)


if __name__ == "__main__":
    unittest.main()
