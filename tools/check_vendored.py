#!/usr/bin/env python3
"""Verify vendored static assets against tools/vendored-pins.json.

The default run is offline: each pinned file's sha256, the version string in
the file header, and the version named in THIRD_PARTY_NOTICES.md must all
match the pin. `--osv` additionally queries api.osv.dev for known advisories;
a network failure exits 2 (a failed check, not a pass). This is a dev tool —
nothing in the kettle runtime package imports it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

OSV_QUERY = "https://api.osv.dev/v1/query"
HEADER_BYTES = 4096
TIMEOUT = 30

REQUIRED_KEYS = ("package", "ecosystem", "version", "sha256")


def load_pins(path: Path) -> dict:
    with path.open(encoding="utf-8") as fp:
        pins = json.load(fp)
    if not isinstance(pins, dict) or not pins:
        raise ValueError(f"{path} must contain a non-empty JSON object")
    for rel, meta in pins.items():
        if not isinstance(meta, dict):
            raise ValueError(f"{path}: pin {rel!r} must be an object")
        for key in REQUIRED_KEYS:
            if not isinstance(meta.get(key), str):
                raise ValueError(f"{path}: pin {rel!r} needs a string {key!r}")
    return pins


def notices_block(notices: str, package: str, filename: str) -> str | None:
    """Return the bullet block naming the package, else None."""
    lines = notices.splitlines()
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped.startswith("- "):
            continue
        hay = stripped.lower()
        if package.lower() not in hay and filename.lower() not in hay:
            continue
        block = [stripped]
        for follow in lines[i + 1 :]:
            if follow.lstrip().startswith("- "):
                break
            block.append(follow)
        return "\n".join(block)
    return None


def check_file(root: Path, rel: str, meta: dict, notices: str) -> list[str]:
    path = root / rel
    if not path.is_file():
        return [f"{rel}: file missing"]
    failures = []
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != meta["sha256"]:
        failures.append(f"sha256 {digest} != pinned {meta['sha256']}")
    header = path.read_bytes()[:HEADER_BYTES].decode("utf-8", errors="replace")
    vpat = r"(?<![\d.])" + re.escape(meta["version"]) + r"(?![\d.])"
    if not re.search(vpat, header):
        failures.append(f"version {meta['version']} not in file header")
    block = notices_block(notices, meta["package"], path.name)
    if block is None:
        failures.append(f"no {meta['package']} entry in THIRD_PARTY_NOTICES.md")
    elif not re.search(vpat, block):
        failures.append(f"notices entry lacks version {meta['version']}")
    return failures


def osv_advisory_ids(meta: dict) -> list[str]:
    """Query OSV for advisories on the pinned version. Raises on network error."""
    body = json.dumps(
        {
            "version": meta["version"],
            "package": {"name": meta["package"], "ecosystem": meta["ecosystem"]},
        }
    ).encode()
    request = urllib.request.Request(
        OSV_QUERY, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        data = json.loads(response.read().decode())
    return [str(v.get("id", "?")) for v in data.get("vulns", [])]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    tools_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pins", type=Path, default=tools_dir / "vendored-pins.json"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=tools_dir.parent,
        help="tree the pinned paths and notices file are relative to",
    )
    parser.add_argument(
        "--notices",
        type=Path,
        default=None,
        help="defaults to <root>/THIRD_PARTY_NOTICES.md",
    )
    parser.add_argument(
        "--osv",
        action="store_true",
        help="also query api.osv.dev for advisories (network; failure exits 2)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve()
    notices_path = args.notices or root / "THIRD_PARTY_NOTICES.md"
    try:
        pins = load_pins(args.pins)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"vendored pins error: {exc}", file=sys.stderr)
        return 2

    notices = ""
    if notices_path.is_file():
        notices = notices_path.read_text(encoding="utf-8", errors="replace")

    failed = False
    for rel, meta in pins.items():
        failures = check_file(root, rel, meta, notices)
        if failures:
            failed = True
            print(f"FAIL {rel}")
            for failure in failures:
                print(f"  {failure}", file=sys.stderr)
        else:
            print(f"OK   {rel} {meta['package']} {meta['version']}")

    if args.osv:
        for rel, meta in pins.items():
            try:
                ids = osv_advisory_ids(meta)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                print(f"FAIL {rel} osv: {exc}", file=sys.stderr)
                return 2
            if ids:
                failed = True
                print(f"FAIL {rel} osv advisories: {', '.join(ids)}")
            else:
                print(f"OK   {rel} osv: no advisories")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
