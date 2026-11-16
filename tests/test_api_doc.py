"""API.md ↔ server.py route-table contract gate.

Parses the routes API.md documents (headings, tier tables, prose mentions)
and the routes `do_GET`/`do_POST` dispatch in `kettle/server.py`, then fails
in either direction: a handler that lands undocumented, or a documented
route that disappears from the dispatch table.

Seed: a route comparison table.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "kettle" / "server.py"
API_DOC = ROOT / "API.md"

METHODS = ("GET", "POST")
# Routes live in the doc as `METHOD /api/path` (headings, prose), as
# | METHOD | `/api/path` | tier-table cells (sometimes `GET/POST`), or as
# bare `/api/path` mentions (Tier 5's open-link has no method column).
_PAIR_TICK_RE = re.compile(r"`(GET|POST|GET/POST)\s+(/api/[^`\s]+)`")
_PAIR_TABLE_RE = re.compile(r"\|\s*(GET|POST|GET/POST)\s*\|\s*`(/api/[^`]+)`")
_PAIR_PROSE_RE = re.compile(r"\b(GET|POST)\s+(/api/[A-Za-z0-9_./<>~-]+)")
_PATH_RE = re.compile(r"`(/api/[^`]+)`")


def _norm_path(path: str) -> str:
    """`/api/git/activity?project=<id>` -> `/api/git/activity`."""
    path = path.split("?")[0].split("#")[0].strip()
    if len(path) > len("/api/"):
        path = path.rstrip("/")
    return path


def _handler_span(text: str, name: str) -> str:
    start = text.index(f"    def {name}(self)")
    end = text.find("\n    def ", start + 1)
    return text[start:end if end != -1 else len(text)]


def server_routes() -> set[tuple[str, str, str]]:
    """{(method, path, kind)} from the dispatch table; kind is exact|prefix."""
    text = SERVER.read_text(encoding="utf-8")
    routes = set()
    for method in METHODS:
        span = _handler_span(text, f"do_{method}")
        for m in re.finditer(r'url\.path\s*==\s*"(/api/[^"]+)"', span):
            routes.add((method, m.group(1), "exact"))
        for m in re.finditer(r'url\.path\.startswith\("(/api/[^"]+)"\)', span):
            routes.add((method, m.group(1), "prefix"))
    return routes


def doc_routes() -> tuple[set[tuple[str, str]], set[str]]:
    """(method, path) pairs asserted in API.md, plus every `/api/` path named."""
    text = API_DOC.read_text(encoding="utf-8")
    pairs, paths = set(), set()
    for regex, m_group, p_group in (
        (_PAIR_TICK_RE, 1, 2),
        (_PAIR_TABLE_RE, 1, 2),
        (_PAIR_PROSE_RE, 1, 2),
    ):
        for m in regex.finditer(text):
            path = _norm_path(m.group(p_group))
            for method in m.group(m_group).split("/"):
                pairs.add((method, path))
            paths.add(path)
    for m in _PATH_RE.finditer(text):
        path = _norm_path(m.group(1))
        if len(path) > len("/api"):
            paths.add(path)
    return pairs, paths


def _covered(routes: set[tuple[str, str, str]], method: str, path: str) -> bool:
    return any(
        meth == method
        and (pat == path if kind == "exact" else path.startswith(pat))
        for meth, pat, kind in routes
    )


class ApiDocContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = server_routes()
        cls.doc_pairs, cls.doc_paths = doc_routes()

    def test_route_table_extracted(self):
        # A dispatch refactor must fail here, not silently pass with zero routes.
        self.assertGreaterEqual(
            len(self.routes), 40,
            "fewer routes than expected — update server_routes() for the "
            "new dispatch style",
        )
        self.assertGreaterEqual(len(self.doc_pairs), 40)

    def test_documented_routes_exist_in_dispatch(self):
        missing = [
            f"{method} {path}"
            for method, path in sorted(self.doc_pairs)
            if not _covered(self.routes, method, path)
        ]
        missing += [
            path
            for path in sorted(self.doc_paths)
            if not any(_covered(self.routes, m, path) for m in METHODS)
        ]
        self.assertEqual(
            [], missing,
            "API.md documents routes absent from server.py dispatch",
        )

    def test_dispatch_routes_are_documented(self):
        undocumented = []
        for method, path, kind in sorted(self.routes):
            if kind == "exact":
                ok = (method, path) in self.doc_pairs or path in self.doc_paths
            else:
                ok = any(p.startswith(path) for p in self.doc_paths)
            if not ok:
                undocumented.append(f"{method} {path} ({kind})")
        self.assertEqual(
            [], undocumented,
            "server.py handlers missing from API.md",
        )

    def test_ping_documents_fence_field(self):
        text = API_DOC.read_text(encoding="utf-8")
        self.assertIn('"fence"', text, "API.md GET /api/ping payload missing 'fence'")
        self.assertIn("curator.fence", text, "API.md missing 'curator.fence' documentation")
        for field in ("status", "mechanism", "enabled"):
            self.assertIn(f"`{field}`", text, f"API.md missing fence field `{field}`")


if __name__ == "__main__":
    unittest.main()
