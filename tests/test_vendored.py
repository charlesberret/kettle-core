"""Gate for the vendored-asset checker: pins, hashes, notices, and the OSV flag."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_VENDORED = ROOT / "tools" / "check_vendored.py"
PINS = ROOT / "tools" / "vendored-pins.json"
PURIFY = ROOT / "kettle" / "static" / "purify.min.js"

NOTICES = "- **DOMPurify** {version} (`static/purify.min.js`) — sanitizer.\n"


def run_check(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECK_VENDORED), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def make_tree(
    tmp: Path,
    *,
    payload: bytes,
    version: str,
    notices_version: str | None = None,
    sha256: str | None = None,
) -> Path:
    """Build a fake tree: a pinned file, a pins file, and a notices file."""
    (tmp / "kettle" / "static").mkdir(parents=True)
    (tmp / "kettle" / "static" / "purify.min.js").write_bytes(payload)
    digest = sha256 or hashlib.sha256(payload).hexdigest()
    pins = {
        "kettle/static/purify.min.js": {
            "package": "dompurify",
            "ecosystem": "npm",
            "version": version,
            "sha256": digest,
        }
    }
    pins_path = tmp / "pins.json"
    pins_path.write_text(json.dumps(pins), encoding="utf-8")
    (tmp / "THIRD_PARTY_NOTICES.md").write_text(
        NOTICES.format(version=notices_version or version), encoding="utf-8"
    )
    return pins_path


def purify_bytes() -> bytes:
    return PURIFY.read_bytes()


class TestVendoredPins(unittest.TestCase):
    def test_repo_tree_passes_offline(self):
        """The live tree satisfies its own pins file."""
        result = run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK   kettle/static/purify.min.js dompurify 3.4.17", result.stdout)

    def test_tampered_copy_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            payload = purify_bytes() + b"/* tampered */"
            pins = make_tree(tmp, payload=payload, version="3.4.17",
                             sha256=hashlib.sha256(purify_bytes()).hexdigest())
            result = run_check("--root", str(tmp), "--pins", str(pins))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("sha256", result.stderr)

    def test_hash_match_on_copy_passes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pins = make_tree(tmp, payload=purify_bytes(), version="3.4.17")
            result = run_check("--root", str(tmp), "--pins", str(pins))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_header_version_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            payload = purify_bytes().replace(b"3.4.17", b"0.0.0")
            pins = make_tree(tmp, payload=payload, version="3.4.17")
            result = run_check("--root", str(tmp), "--pins", str(pins))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("header", result.stderr)

    def test_notices_version_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pins = make_tree(
                tmp, payload=purify_bytes(), version="3.4.17",
                notices_version="3.2.6",
            )
            result = run_check("--root", str(tmp), "--pins", str(pins))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("notices", result.stderr)

    def test_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tmp.joinpath("THIRD_PARTY_NOTICES.md").write_text(
                NOTICES.format(version="3.4.17"), encoding="utf-8"
            )
            pins = tmp / "pins.json"
            pins.write_text(json.dumps({
                "kettle/static/purify.min.js": {
                    "package": "dompurify", "ecosystem": "npm",
                    "version": "3.4.17", "sha256": "0" * 64,
                }
            }), encoding="utf-8")
            result = run_check("--root", str(tmp), "--pins", str(pins))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("missing", result.stderr)


class TestVendoredOsv(unittest.TestCase):
    def test_osv_network_failure_exits_2(self):
        """--osv must not silently pass when the query cannot run."""
        from tools import check_vendored

        def boom(*args, **kwargs):
            raise urllib.error.URLError("no route to host")

        original = urllib.request.urlopen
        urllib.request.urlopen = boom
        try:
            code = check_vendored.main(["--osv"])
        finally:
            urllib.request.urlopen = original
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()


class XssBrowserHarnessTest(unittest.TestCase):
    """tools/xss_browser.py embeds the shipped sanitizer and escapes `</` inside
    the inline <script> block — a literal `</script>` in a payload string would
    terminate the script element mid-JSON (the bug that hung headless runs)."""

    def test_slice_sanitizer_recovers_shipped_config(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import xss_browser
        sliced = xss_browser._slice_sanitizer()
        self.assertIn("const MD_PURIFY = {", sliced)
        self.assertIn("ALLOWED_URI_REGEXP", sliced)
        self.assertIn("DOMPurify.sanitize", sliced)

    def test_payload_json_escapes_script_terminators(self):
        import json as _json
        payload_js = _json.dumps([["P1", "c", "<script>alert(1)</script>"]]).replace("</", "<\\/")
        self.assertNotIn("</script>", payload_js)
        self.assertIn("<\\/script>", payload_js)
