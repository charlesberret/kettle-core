# AGENTS.md — agent orientation for kettle-core

Runtime-neutral entry for any coding agent. `CLAUDE.md` carries the same facts
plus conventions; `docs/README.md` indexes every doc with per-file verdicts. (verified: CLAUDE.md, docs/README.md)

## What this is

Kettle is the local-first review desk for agent work: a curator packs a short
brief per queue item, the reviewer reads/edits/rules, a sweep closes the
sitting and restocks. (verified: README.md; queue/open/sweep subcommands in kettle/cli.py:1356–1379)

This repository owns the Python core, first-class CLI, localhost API, `.kettle/`
desk format, curator kits, and reference web UI. Sibling viewports
(kettle-desktop, kettle-vscode) are separate repos. (verified: tree — kettle/server.py, kettle/cli.py, kettle/kits/, kettle/static/index.html; README.md:9)

## Requirements and try-it

- Python 3.11+; zero pip runtime dependencies — server and CLI are stdlib-only. (verified: pyproject.toml:10 `requires-python = ">=3.11"`, :27 `dependencies = []`)
- Try it: `pip install -e .`, then `kettle doctor` (install health, read-only)
  and `kettle-web` or `kettle --web` for the browser sitting on 127.0.0.1:4242. (verified: console scripts pyproject.toml:43–44; `doctor` subparser kettle/cli.py:1308–1311; `kettle doctor` ran → all checks green, exit 0; DEFAULT_PORT kettle/server.py:143)
- A bare `kettle` execs `kettle-tui` when it is on PATH. (verified: kettle/kettle_main.py:98–102)
- Other install paths (durable venv, standalone binary, wheel): INSTALL.md. (verified: INSTALL.md; tools/build-binary.sh; packaging/kettle.spec)
- `kettle --version` currently prints `kettle 0.2.0 (api 0, desk schema 0)`. (verified: ran `kettle --version`; integers kettle/kettle_contract.py:17–18)

## Where things are

| Need | File |
|------|------|
| Doc index with verdicts | docs/README.md (verified: docs/README.md) |
| Module map, invariants, conventions | CLAUDE.md (verified: CLAUDE.md) |
| HTTP/NDJSON contract | API.md; integers in kettle/kettle_contract.py:17–18 (verified: GET /api/ping route kettle/server.py:2074) |
| Tests (serial suite) | tests/ — `python3 -m pytest` → 797 passed (verified: ran 2026-11-13, 166 s) |

## Boundaries

- Write-box: this repository tree only. (verified: policy — CLAUDE.md:59–61 handoff discipline)
- Run-critical files are **handoff-only — never edit from inside Kettle**:
  `kettle/server.py`, `kettle/static/index.html`, `kettle/kettle_main.py`,
  `projects.json`, `settings.json`. (verified: CLAUDE.md:63–69)
- Never bind or signal port 4242 from agent tooling — it is the live window's
  port. (verified: CLAUDE.md:71; DEFAULT_PORT kettle/server.py:143)

## Tag legend

` (verified: path_or_command)` = claim checked against the live tree.
`DRAFT — needs maintainer check:` = not verifiable from the public tree alone.
