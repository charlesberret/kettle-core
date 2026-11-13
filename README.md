# Kettle Core

**The local-first review desk for agent work.** (verified: pyproject.toml:8 description; queue→editor→ruling subcommands kettle/cli.py:1356–1379)

[![Tests](https://github.com/charlesberret/kettle-core/actions/workflows/test.yml/badge.svg)](https://github.com/charlesberret/kettle-core/actions/workflows/test.yml) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](./LICENSE) (verified: workflow .github/workflows/test.yml exists; python floor pyproject.toml:10; license LICENSE + pyproject.toml:11 — badge rendering is external)

Kettle helps you review work prepared by coding and writing agents. A curator packs a short brief for each queue item; you read, edit, comment, and approve; a sweep closes the sitting and restocks the queue. (verified: found/queue/open/sweep mechanics — kettle/cli.py:1348–1395, kettle/sweepkit.py)

This repository owns the Python core, first-class CLI, localhost API, desk format, curator kits, and reference web UI. (verified: this tree — kettle/server.py, kettle/cli.py, kettle/kits/, kettle/static/index.html) The public project home is **[charlesberret/kettle](https://github.com/charlesberret/kettle)**. DRAFT — needs maintainer check: external repo link not verifiable from this tree. See [`docs/REVIEW.md`](./docs/REVIEW.md) to review the tree. (verified: docs/REVIEW.md exists)

```text
queue  →  editor  →  ruling
          ↕
   project/.kettle/
```

_(verified: `.kettle/` desk dir — kettle/server.py:638–670; flow verbs — kettle/cli.py:1356–1379)_

## Try it

Kettle requires Python 3.11 or newer and a supported agent CLI with its own authentication already configured. The default curator is [Claude Code](https://docs.anthropic.com/en/docs/claude-code); Kettle never asks for or stores the provider API key. (verified: requires-python pyproject.toml:10; provider table kettle/runtime.py:640–646; default claude kettle/runtime.py:674–678; ambient env-var names only, no key storage — kettle/curator.py:98–113)

```sh
git clone https://github.com/charlesberret/kettle-core.git  # verified: repo URL = pyproject.toml:31
cd kettle-core                                              # verified: clone dir name
python3 -m venv .venv                                       # verified: stdlib venv
.venv/bin/pip install -e .                                  # verified: pyproject.toml [build-system] + [project.scripts]
.venv/bin/kettle doctor                                     # verified: doctor subparser kettle/cli.py:1308–1311 (ran `kettle doctor` → all checks green)
.venv/bin/kettle-web                                        # verified: console script pyproject.toml:44
```

`doctor` accepts that `.venv/bin/kettle` even when `kettle` is not on PATH. (verified: invoked-not-on-PATH accepted — `_invoked_kettle` kettle/cli.py:300–312) Activate the venv with `source .venv/bin/activate` before the bare commands below, or keep the `.venv/bin/` prefix.

Open [http://127.0.0.1:4242](http://127.0.0.1:4242), add a project folder, and complete the founding interview. A founding sentence is required. (verified: DEFAULT_PORT kettle/server.py:143; founding sentence = required `--note` kettle/cli.py:1338–1340) You can also stay in the terminal:

```sh
kettle projects                    # verified: cli.py:1306 (ran → exit 0, "no desks registered yet")
kettle add ~/path/to/project       # verified: add cli.py:1336–1341
kettle queue <project>             # verified: queue cli.py:1356
kettle open <project> <entry>      # verified: open cli.py:1357–1361
kettle chat <project> <entry>      # verified: chat cli.py:1367–1369
kettle sweep-status <project>      # verified: sweep-status cli.py:1370–1371
```

Run `kettle --help` and `kettle <command> --help` for the installed command surface. (verified: unified help + version kettle/kettle_main.py:136–141; subcommand argparse help kettle/cli.py:1274–1396) See [INSTALL.md](./INSTALL.md) for a durable user installation and PATH hygiene. (verified: INSTALL.md exists)

## What is a desk?

The desk is ordinary, inspectable project state: (verified: file set named at kettle/server.py:875–884)

```text
project/
  .kettle/
    PROJECT.md
    MEMORY.md
    FAMILIARITY.md
    SWEEP-ACTIONS.md
    outbound/
    runtime/        # high-churn state; exclude from file sync
```

_(verified: PROJECT.md/MEMORY.md/FAMILIARITY.md/SWEEP-ACTIONS.md — kettle/server.py:875–884; outbound/ — kettle/cli.py:1387; runtime/ — kettle/server.py:670)_

Every viewport attaches to the same desk and API: (verified: one registry + one route set serve web and CLI — kettle/server.py, kettle/cli.py)

- `kettle-web` / `kettle --web`, the HTTP sitting, and the CLI subcommands ship here. (verified: console scripts pyproject.toml:43–44; `--web` in SERVER_FLAGS kettle/kettle_main.py:41–47) Bare `kettle` execs [kettle-tui](https://github.com/charlesberret/kettle-tui). (verified: os.execvp kettle/kettle_main.py:98–102 — DRAFT — needs maintainer check: external repo link)
- [kettle-vscode](https://github.com/charlesberret/kettle-vscode) serves VS Code and Cursor. DRAFT — needs maintainer check: external repo not in this tree
- [kettle-desktop](https://github.com/charlesberret/kettle-desktop) is a thin macOS shell over this repository's web UI. (verified: desktop sidecar build contract packaging/kettle.spec:70–74 — DRAFT — needs maintainer check: external repo link)

Adapters never own desk migrations or product semantics. (verified: migration lives here — kettle/migrate.py) The versioned contract is published by `GET /api/ping`; current API and desk-schema versions live in [kettle_contract.py](./kettle/kettle_contract.py). (verified: route kettle/server.py:2074; integers kettle/kettle_contract.py:17–18,33–34)

## Setsweep migration

Kettle is the continuation of Setsweep. The transition is intentionally non-destructive: (verified: dual-read + migrate — kettle/server.py:638–643, kettle/migrate.py)

- New projects use `.kettle/`. (verified: desk_dir kettle/server.py:638–670)
- Existing `.setsweep/` desks are used in place when no `.kettle/` desk exists. (verified: legacy fallback kettle/server.py:638–643)
- `kettle` and `kettle-watch` are canonical; the old `setsweep` command names remain compatibility aliases for now. (verified: pyproject.toml:43–49)
- The core recognizes both `app: "kettle"` and legacy `app: "setsweep"` peers on port 4242. (verified: kettle/server.py:3406)
- Branding alone does not change the API or desk-schema contract integers. (verified: both still 0 — kettle/kettle_contract.py:17–18)

Kettle never creates two live desks for the same project. `kettle migrate` handles the final on-disk rename. The command is a dry run by default. `--apply` writes the change. (verified: dry-run default + split refusal — kettle/cli.py:1314–1330) See [INSTALL.md § Migrating from Setsweep](./INSTALL.md#migrating-from-setsweep). (verified: section exists in INSTALL.md)

## Development

The runtime is Python standard library only. (verified: pyproject.toml:27 `dependencies = []`) Development and test dependencies are optional: (verified: dev extras pyproject.toml:35–40)

```sh
python3 -m venv .venv                     # verified: stdlib venv
.venv/bin/pip install -e '.[dev]'         # verified: dev extras pyproject.toml:35–40
.venv/bin/python -m pytest                # verified: pytest config pyproject.toml:69–71 (suite ran 2026-11-13: 797 passed in 166 s)
python3 tools/check_family.py             # verified: tools/check_family.py exists
```

The test suite is serial because several integration tests replace module-level server state and bind ephemeral localhost ports. (verified: ephemeral-port fixtures — tests/test_server.py:2709 `port=0`, :606) Cross-repository validation is documented in [docs/REPOSITORIES.md](./docs/REPOSITORIES.md). (verified: docs/REPOSITORIES.md exists)

## Security and privacy

- The server binds to `127.0.0.1`. (verified: ThreadingHTTPServer(("127.0.0.1", port)) kettle/server.py:3391)
- File access is resolved and fenced to registered project roots, plus any explicitly configured `KETTLE_ALLOWED_ROOTS`. (verified: safe_path kettle/server.py:799; env root list :412)
- Founding interviews use a deterministic, tool-less survey snapshot. (verified: kettle/survey.py:1–8)
- Outbound email, Slack, webhooks, and launch actions are staged as desk egress; Kettle does not transmit them. (verified: "mail/Slack/webhooks… stage or egress only" kettle/server.py:893; egress writes desk memos only — kettle/egress.py:15 KINDS, kettle/cli.py:1387)
- There is no telemetry or analytics endpoint. (verified: no telemetry/analytics references in kettle/*.py)

Please report vulnerabilities privately as described in [SECURITY.md](./SECURITY.md). (verified: SECURITY.md exists)

## Documentation

- [Architecture and invariants](./ARCHITECTURE.md) (verified: exists)
- [HTTP and NDJSON API](./API.md) (verified: exists)
- [Install guide](./INSTALL.md) (verified: exists)
- [Repository ownership and compatibility](./docs/REPOSITORIES.md) (verified: exists)
- [Viewport capability matrix](./docs/PLATFORMS.md) (verified: exists)
- [Curator kits](./kettle/kits/README.md) (verified: exists)
- [Roadmap](./ROADMAP.md) (verified: exists)
- [Changelog](./CHANGELOG.md) (verified: exists)
- [Contributing](./CONTRIBUTING.md) (verified: exists)

## Status

Kettle is pre-1.0 and already used for real review sittings. (verified: pre-1.0 — version 0.2.0 pyproject.toml:7; DRAFT — needs maintainer check: "used for real review sittings" not checkable from the tree) Interfaces may change while the product is shaped, but changes to the desk and API are tracked explicitly through their contract versions. (verified: api_version/desk_schema_version integers kettle/kettle_contract.py:17–18,33–34)

## License

Kettle Core is MIT licensed. (verified: LICENSE; pyproject.toml:11) Bundled web assets retain their own licenses; see [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md). (verified: THIRD_PARTY_NOTICES.md exists)
