# Tests

Stdlib-style unit tests for kettle-core. Run from the repo root:

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

| Module | Covers |
|--------|--------|
| `test_server.py` | HTTP routes, file fence, founding, streams (serial) |
| `test_cli.py` | CLI viewport (`cli.main`) |
| `test_runtime.py` | Curator adapter / usage / events |
| `test_lineage.py` | Edit attribution |
| `test_kits.py` | Kit load and prompts |
| `test_watch.py` | Folder-watch intake |
| `test_curator.py` | Provider settings / catalog |
| `test_egress.py` | Staged outbound |
| `test_frontend.py` | `static/index.html` script syntax gate |
| `test_ui_copy.py` | Shared UI copy keys |
| `test_contract.py` | Contract versions / family check |
| `test_palette.py` / `test_theme_catalog.py` | Theme packs |
| `test_syntax.py` | Highlighter + TUI buffer helpers |
| `test_kettle_main.py` | Entrypoint routing |
| `test_survey.py` / `test_sweepkit.py` | Survey + mechanical close |
| `test_gitmap.py` | Git/mtime activity heatmap (`kettle/gitmap.py`) |
| `test_judge.py` | Versioned sitting judge (`tools/judge`): hash, order, errors, schema |
| `test_migrate.py` | `kettle migrate` (`.setsweep/` → `.kettle/`, dry-run vs `--apply`) |
| `test_check_family.py` | Sibling repo contract compatibility and clean trees (`tools/check_family.py`) |
| `test_vendored.py` | Pinned static assets and OSV advisories (`tools/check_vendored.py`) |
| `test_stranger_sitting.py` | End-to-end stranger sitting against stub curator (`tools/stranger_sitting.py`) |

Some modules redirect `server` globals into a tempdir and must run **serially**
(the default `pytest` config does not use xdist).

## Test helpers

Standalone verification tools in `tools/`:

- `tools/check_family.py`: Status and contract compatibility checker across sibling repos (`kettle-desktop`, `kettle-vscode`) with optional serial test runner.
- `tools/check_vendored.py`: Verifies pinned static assets (hashes, header versions, notices) against `tools/vendored-pins.json`, with optional `--osv` advisory checks.
- `tools/stranger_sitting.py`: Walks a complete end-to-end stranger sitting against a stub curator on an isolated ephemeral desk.
- `tools/stranger_install.py`: Literal INSTALL.md walkthrough in a throwaway HOME — venv + editable install, doctor, register, stub-curator found, `kettle-web` boot on an explicit non-4242 port, SIGTERM teardown.
- `tools/xss_browser.py`: Runs the markdown-XSS payload suite through the vendored DOMPurify config in real headless Chrome; fails on any fired script vector.
