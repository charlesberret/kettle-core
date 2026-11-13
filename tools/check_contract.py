#!/usr/bin/env python3
"""Verify the contract integers in kettle_contract.py against code and docs.

``kettle/kettle_contract.py`` is the single source of truth for ``API_VERSION``
and ``DESK_SCHEMA_VERSION``. This check confirms the same integers are what the
code advertises and what the docs claim:

* ``identity()`` returns the constants by name (no copied literal can drift).
* ``GET /api/ping`` in ``kettle/server.py`` spreads ``kettle_contract.identity()``
  into its response, so the advertised values are the parsed ones.
* ``API.md`` states the same integers next to ``api_version`` /
  ``desk_schema_version`` (JSON-literal or ``NAME = <int>`` claims).

Prints one OK/FAIL line per check. Exit 0 when all pass, 1 on any mismatch,
2 on unreadable input. This is a dev tool — nothing in the kettle runtime
package imports it.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

CONTRACT_REL = Path("kettle") / "kettle_contract.py"
SERVER_REL = Path("kettle") / "server.py"
API_MD_REL = Path("API.md")

CONTRACT_NAMES = ("API_VERSION", "DESK_SCHEMA_VERSION")
DOC_KEYS = (
    ("api_version", "API_VERSION"),
    ("desk_schema_version", "DESK_SCHEMA_VERSION"),
)


def contract_integers(tree: ast.Module, path: Path) -> dict[str, int]:
    """Literal integer values of the contract constants. Raises on bad input."""
    found: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and target.id in CONTRACT_NAMES
            and isinstance(value, ast.Constant)
            and type(value.value) is int
        ):
            found[target.id] = value.value
    missing = set(CONTRACT_NAMES) - found.keys()
    if missing:
        raise ValueError(f"{path} lacks literal integer values for {sorted(missing)}")
    if any(value < 0 for value in found.values()):
        raise ValueError(f"{path} contract versions must be nonnegative integers")
    return found


def identity_field_names(tree: ast.Module) -> dict[str, str] | None:
    """Map identity()'s dict keys to the module Names they return, else None."""
    for node in tree.body:
        if not (isinstance(node, ast.FunctionDef) and node.name == "identity"):
            continue
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict)):
                continue
            mapping = {}
            for key, value in zip(sub.value.keys, sub.value.values):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and isinstance(value, ast.Name)
                ):
                    mapping[key.value] = value.id
            return mapping
    return None


def ping_spreads_identity(source: str) -> bool:
    """The /api/ping route spreads kettle_contract.identity() into its JSON."""
    route = re.search(r"(?:elif|if)\s+url\.path\s*==\s*[\"']/api/ping[\"']", source)
    if route is None:
        return False
    nxt = source.find("elif url.path", route.end())
    block = source[route.end() : nxt if nxt > route.end() else len(source)]
    return re.search(r"\*\*\s*(?:kettle_contract\.)?identity\s*\(", block) is not None


def doc_claims(text: str, key: str) -> list[tuple[int, int]]:
    """(line, value) for every ``"<key>": <int>`` / ``KEY = <int>`` claim."""
    pattern = re.compile(
        r"[\"'`]?\b" + re.escape(key) + r"\b[\"'`]?\s*[:=]\s*(\d+)", re.IGNORECASE
    )
    claims = []
    for lineno, line in enumerate(text.splitlines(), 1):
        claims.extend((lineno, int(m.group(1))) for m in pattern.finditer(line))
    return claims


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    tools_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=tools_dir.parent,
        help="tree the checked paths are relative to",
    )
    parser.add_argument(
        "--contract", type=Path, default=None, help="defaults to <root>/kettle/kettle_contract.py"
    )
    parser.add_argument(
        "--server", type=Path, default=None, help="defaults to <root>/kettle/server.py"
    )
    parser.add_argument(
        "--api-md", dest="api_md", type=Path, default=None, help="defaults to <root>/API.md"
    )
    return parser.parse_args(argv)


def report(failures: list[str], label: str, detail: str, state: dict) -> None:
    if failures:
        state["failed"] = True
        print(f"FAIL {label}")
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
    else:
        print(f"OK   {label} {detail}".rstrip())


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve()
    contract_path = args.contract or root / CONTRACT_REL
    server_path = args.server or root / SERVER_REL
    api_md_path = args.api_md or root / API_MD_REL

    try:
        contract_src = contract_path.read_text(encoding="utf-8")
        contract_tree = ast.parse(contract_src, filename=str(contract_path))
        integers = contract_integers(contract_tree, contract_path)
    except (OSError, ValueError, SyntaxError) as exc:
        print(f"contract error: {exc}", file=sys.stderr)
        return 2
    try:
        server_src = server_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"server error: {exc}", file=sys.stderr)
        return 2
    try:
        api_md = api_md_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"API.md error: {exc}", file=sys.stderr)
        return 2

    state = {"failed": False}

    report(
        [],
        "contract integers",
        f"API_VERSION={integers['API_VERSION']} "
        f"DESK_SCHEMA_VERSION={integers['DESK_SCHEMA_VERSION']}",
        state,
    )

    mapping = identity_field_names(contract_tree)
    failures = []
    if mapping is None:
        failures.append(f"{contract_path}: no identity() dict return found")
    else:
        for key, name in DOC_KEYS:
            if mapping.get(key) != name:
                failures.append(f"identity() {key!r} returns {mapping.get(key)!r}, not {name}")
    detail = (
        " ".join(f"{key}<-{mapping.get(key)}" for key, _ in DOC_KEYS)
        if mapping is not None
        else ""
    )
    report(failures, "identity() single-source", detail, state)

    failures = []
    if not ping_spreads_identity(server_src):
        failures.append(f"{server_path}: /api/ping does not spread kettle_contract.identity()")
    report(
        failures, "/api/ping advertises identity()", "server.py spreads kettle_contract.identity()", state
    )

    for key, name in DOC_KEYS:
        expected = integers[name]
        claims = doc_claims(api_md, key)
        failures = []
        if not claims:
            failures.append(f"{api_md_path}: no {key!r} integer claim found")
        for lineno, value in claims:
            if value != expected:
                failures.append(f"{api_md_path}:{lineno}: claims {key} = {value}, contract is {expected}")
        detail = (
            f"claims {expected} at line(s) {', '.join(str(ln) for ln, _ in claims)}"
            if claims
            else ""
        )
        report(failures, f'API.md "{key}"', detail, state)

    return 1 if state["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
