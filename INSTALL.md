# Installing Kettle

Kettle needs **Python 3.11+** and a curator CLI (default: **`claude`**, logged in). The
server and the CLI viewport are pure stdlib — no pip runtime dependencies. (verified: pyproject.toml:10, :27; default provider kettle/runtime.py:674–678)

Source: [github.com/charlesberret/kettle-core](https://github.com/charlesberret/kettle-core) (verified: = pyproject.toml:31 Repository)

## Install

Three ways in. Pick by what you are: a user, a stranger with no Python, or a contributor.

| You want | Do this | You get |
|---|---|---|
| To use Kettle | Clone, then `python3 -m venv ~/.kettle-venv && ~/.kettle-venv/bin/pip install -e .` and link `~/.kettle-venv/bin/kettle` onto your PATH (see the README) | `kettle` on PATH, with no other Python packages to install (verified: editable install yields the console scripts — pyproject.toml:42–44; deps :27) |
| No Python at all | Build the binary from a checkout (see [Standalone binary](#standalone-binary)) | One 9 MB file; sitting, kits and interpreter are inside it (verified: bundle contents — packaging/kettle.spec packages static/+kits+interpreter; DRAFT — needs maintainer check: 9 MB size not stated in tree) |
| To work on Kettle | Clone, then `python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'` | Editable checkout: docs, kits and prompts edit in place (verified: package data maps to the kettle/ tree — pyproject.toml:59–64) |

Kettle is not on PyPI yet, and there are no release downloads yet. A package named `kettle` on PyPI is an unrelated project; do not install it for Kettle. DRAFT — needs maintainer check: PyPI namespace state is external (nothing in this tree publishes)

All three answer the same way:

```sh
kettle --version          # kettle X.Y.Z (api 0, desk schema 0) — verified: ran → "kettle 0.2.0 (api 0, desk schema 0)" (kettle_main.py:142–149)
kettle doctor             # install health, read-only — verified: cli.py:1308–1311 (ran → all checks green, exit 0)
kettle projects           # the CLI viewport — verified: cli.py:1306 (ran → "no desks registered yet")
kettle                    # Textual TUI (requires kettle-tui) — starts the web sidecar on the default port 4242 if none is live; verified: execs kettle-tui kettle_main.py:98–102,153–154
kettle-web                # the sitting in a browser — verified: console script pyproject.toml:44
kettle --web              # same as kettle-web — verified: SERVER_FLAGS kettle_main.py:41–47,155–156
```

`kettle doctor` never repairs, never deletes PATH entries, and never binds or probes port
`4242` — that is the live window's port. (verified: read-only kettle/cli.py:179,736; never probes 4242 :223,677 — ran `kettle doctor`: reported server-not-running without binding)

### The rule that matters: one `kettle` on PATH

Two installs answering to the same name is the only install problem that actually bites.
`kettle doctor` fails when `which -a kettle` finds installs that resolve to genuinely
different targets; a single install anywhere is fine, canonical venv or not.
Invoking the checkout binary directly (`.venv/bin/kettle doctor`) is also fine
when nothing named `kettle` is on PATH. That is the clone README's first check. (verified: resolve/extras logic kettle/cli.py:325–374; invoked-not-on-PATH accepted :300–312)

```sh
which -a kettle    # expect one path (or several symlinks to the same file) — verified: standard shell lookup
hash -r            # after any change, clear the shell's command cache — verified: shell builtin
kettle doctor      # verified: cli.py:1308 (ran → all green)
```

### Standalone binary

Build it yourself from a checkout — no Python needed on the machine that runs the result: (verified: PyInstaller spec — packaging/kettle.spec)

```sh
tools/build-binary.sh            # writes dist/kettle, then smoke-tests it — verified: script exists; throwaway venv + smoke at tools/build-binary.sh
./dist/kettle --version          # verified: same --version path as the console script (kettle_main.py:142–149)
```

The script builds in a throwaway venv (PyInstaller is a build-time dependency only; the
shipped package stays stdlib-only), bundles `static/` and `kits/` inside the executable,
and then proves the bundle: `doctor`, an ephemeral-port server boot, `GET /api/ping` with
the discovery token, and `GET /` returning the real sitting. It never uses port 4242.
(verified: `--port 0` boot + hard refusal if port lands on 4242 — tools/build-binary.sh:59–76; discovery-token ping :74–78)

Use the binary for a machine without Python, a stranger trying Kettle once, or a hook
script that must not depend on which interpreter is on PATH.

The same spec builds a **directory** bundle for hosts that launch the core as a sidecar
(kettle-desktop): `KETTLE_BUNDLE=onedir KETTLE_BUNDLE_NAME=kettle-sidecar python -m
PyInstaller packaging/kettle.spec`. A sidecar starts on every app launch, and a one-file
bundle re-extracts itself to a temp directory each time.
(verified: env vars read at packaging/kettle.spec:73–74; sidecar intent :70 — DRAFT — needs maintainer check: kettle-desktop is an external repo)

### Contributor checkout

```sh
git clone https://github.com/charlesberret/kettle-core.git  # verified: = pyproject.toml:31
cd kettle-core                                              # verified: clone dir name
python3 -m venv .venv                                       # verified: stdlib venv
.venv/bin/pip install -e '.[dev]'                           # verified: pyproject.toml [project.scripts] + [project.optional-dependencies] dev
.venv/bin/kettle doctor                                     # verified: cli.py:1308 (ran → all green)
.venv/bin/python -m pytest -q                               # verified: suite ran 2026-11-13 → 797 passed, 127 subtests in 166 s — use the venv's python: a system python3 tests a different interpreter
```

**Reinstall rule.** The installable unit is the `kettle/` package. If `kettle doctor`
reports `package-import` red — the package does not import, or its bundled `static/` and
`kits/` are missing — reinstall editable: (verified: `package-import` is a real doctor row — ran `kettle doctor` → "ok package-import 18 modules importable"; check at kettle/cli.py:396–426)

```sh
.venv/bin/pip install -e .   # verified: pyproject.toml [build-system] + [project.scripts]
```

`~/.kettle-venv` is still a perfectly good home for that venv, and the desktop build
script looks for it, but nothing requires it any more. (verified: no in-tree code requires `~/.kettle-venv`; DRAFT — needs maintainer check: desktop build script lives in the external kettle-desktop repo)

### Wheel

```sh
python3 -m build --wheel                  # DRAFT — needs maintainer check: requires the `build` package / a venv (not run here per sprint rule)
python3 -m pip install dist/kettle-*.whl  # DRAFT — needs maintainer check: built wheel artifact not in tree
```

The wheel ships the `kettle` package **plus** bundled `static/` (the sitting) and `kits/`
(prompts and kind playbooks), so a non-editable install serves the browser UI. CI builds
the wheel, audits that package data, installs into a clean venv, and smokes `kettle
--help`, imports, doctor, and a short server boot (`GET /`, `/api/ping`, `/api/kits`) on
an ephemeral port. (verified: package-data pyproject.toml:59–64 ships static/+kits/+projects.example.json; CI workflow .github/workflows/test.yml exists — step detail spot-checked by docs/README.md verdict)

## Other ways to open Kettle

The public **product home** is
[charlesberret/kettle](https://github.com/charlesberret/kettle). This repository
is the runnable core. (verified: = pyproject.toml:30 Homepage; core contents in this tree) Other hosts are adapters over it:

| Host | Repo | Notes |
|------|------|--------|
| macOS `.app` | [kettle-desktop](https://github.com/charlesberret/kettle-desktop) | Electron shell; general public install later (verified: sidecar build contract packaging/kettle.spec:70 — DRAFT — needs maintainer check: external repo) |
| VS Code / Cursor | [kettle-vscode](https://github.com/charlesberret/kettle-vscode) | One VSIX for both hosts (DRAFT — needs maintainer check: external repo, not in this tree) |

Neither is required for CLI or browser use of this core. (verified: CLI and web paths need no adapter — kettle/cli.py, kettle/server.py)

## Viewports

This repo ships the browser/server and CLI viewports. (verified: kettle/server.py + kettle/cli.py + kettle/static/)

```
kettle                          Textual TUI (requires kettle-tui on PATH)      # verified: execs kettle-tui kettle_main.py:98–102
kettle-web                      HTTP sitting host (browser + desktop sidecar) # verified: console script pyproject.toml:44
kettle --web [--port N]         same as kettle-web                            # verified: SERVER_FLAGS kettle_main.py:41–47
kettle projects                 list registered desks                         # verified: cli.py:1306 (ran → exit 0)
kettle themes                   list bundled and user color themes            # verified: cli.py:1307
kettle add     <folder>         register a folder as a desk                   # verified: cli.py:1336–1341
kettle init                      register the current folder                  # verified: cli.py:1342–1347
kettle found   <project>        curator founds the desk                       # verified: cli.py:1348–1349
kettle queue   <project>        show a desk's queue                           # verified: cli.py:1356
kettle open    <project> <id>   edit the file in the built-in TUI (--external for $EDITOR)  # verified: cli.py:1357–1361
kettle edit    <project> <id>   same as `open` (built-in syntax-colored TUI)  # verified: cli.py:1362–1366
kettle chat    <project> [id]   talk to the curator                           # verified: cli.py:1367–1369
kettle lineage <project>        who edited what                               # verified: cli.py:1350–1353
kettle bind    <project>        add lineage directive to CLAUDE.md            # verified: cli.py:1354–1355
kettle doctor                   install + runtime health                      # verified: cli.py:1308–1311 (ran → all green)
kettle migrate [--apply]        migrate .setsweep/ → .kettle/ (dry-run by default)  # verified: cli.py:1312–1335
kettle sweep-status <project>   CLOSE readiness                               # verified: cli.py:1370–1371
kettle sweep-close  <project>   quiet mechanical CLOSE                        # verified: cli.py:1372–1373
kettle sweep-archive <project>  archive queue entries                         # verified: cli.py:1374–1379
kettle refresh-briefs <project> rewrite briefs on the current queue (no restock)  # verified: cli.py:1380–1386
kettle egress <project> …       stage a desk egress memo                      # verified: cli.py:1387–1393
kettle egress-status <project>  list staged egress memos                      # verified: cli.py:1394–1395
```

Full help: `kettle --help` prints this list plus `kettle.__version__`. `kettle <cmd>
--help` prints that subcommand's own argparse help (usage/arguments) — it does not
print the version. (verified: doc+version print kettle_main.py:136–141; per-subcommand argparse kettle/cli.py:1274–1396)

## Auth — Kettle stores no key

It uses the active curator CLI’s own login: (verified: provider table + ambient env names — kettle/runtime.py:640–646, kettle/curator.py:98–113)

| Provider | CLI | Typical ambient auth |
|----------|-----|----------------------|
| Claude (default) | `claude` | Claude login / `ANTHROPIC_API_KEY` (verified: default kettle/runtime.py:674–678; ambient auth row kettle/curator.py:112) |
| Grok | `grok` | Grok login / `XAI_API_KEY` (verified: kettle/curator.py:98,113; provider row runtime.py:643) |
| ChatGPT | `codex` | ChatGPT login / `OPENAI_API_KEY` or `CODEX_API_KEY` (verified: kettle/curator.py:99; codex→chatgpt alias runtime.py:654) |
| Gemini | `gemini` | Gemini login / `GEMINI_API_KEY` (verified: kettle/curator.py:100; provider row runtime.py:645) |

No API key is ever entered into Kettle. (verified: no key storage — ambient login + env-var names only, kettle/curator.py:98–113)

## Registering a desk

The project registry is `projects.json` (see `kettle/projects.example.json`). Override with
`DESK_PROJECTS`. Resolution without an override prefers the shared Kettle user registry
when it exists (`~/Library/Application Support/Kettle/projects.json` on macOS), then an
existing legacy Setsweep registry, then a repo-local `projects.json` in a source checkout.
See [`API.md`](./API.md).
(verified: resolution order kettle/server.py:91–115 — DESK_PROJECTS :115, Kettle user path :91, legacy Setsweep :100, repo-local fallback; projects.example.json ships in package data pyproject.toml:63)

Each project points at a directory; new desk state lives in `<root>/.kettle/`.
An existing `<root>/.setsweep/` desk remains active in place until explicitly
migrated, preventing split state. Add a project with `kettle add <dir>`, by editing
the registry, or via the app's admin panel. The
bundled Electron `.app` always uses Application Support (sets `DESK_PROJECTS`).
(verified: .kettle/ desk dir + .setsweep/ dual-read kettle/server.py:638–643; `kettle add` cli.py:1336; admin route kettle/server.py:2129; bundled-app DESK_PROJECTS note kettle/server.py:15)

### Migrating from Setsweep

`kettle migrate` renames legacy desks and, when applicable, moves the legacy user
registry. **Dry-run is the default** (prints the plan, writes nothing). Pass
`--apply` to write. (verified: mutually-exclusive --apply/--dry-run, default dry — kettle/cli.py:1312–1330; registry move kettle/migrate.py:201–209)

```sh
kettle migrate              # dry-run: show what would change — verified: default mode cli.py:1314–1330
kettle migrate --apply      # rename .setsweep/ → .kettle/ (and registry if needed) — verified: cli.py:1324; migrate.py:201–209
kettle migrate --apply mydesk   # one project only (skips user-registry move) — verified: project arg cli.py:1331–1334
```

Rules:

- One writable desk per project: if both `.kettle/` and `.setsweep/` already exist,
  migrate **refuses** (exit status 1) and changes nothing. Resolve the split by hand. (verified: refusal stated kettle/cli.py:1318–1319; dual-read vs split kettle/server.py:638–643)
- Happy path is a rename of `.setsweep/` → `.kettle/` (not a copy that leaves both). (verified: rename semantics kettle/migrate.py; dry-run prints plan kettle/cli.py:1315–1319)
- When `DESK_PROJECTS` is unset and only the legacy Setsweep user registry exists,
  `--apply` moves `projects.json` (and a sibling `settings.json` when present) to the
  Kettle user path. If the Kettle registry already exists, the registry step is skipped. (verified: kettle/migrate.py:201–209)

`kettle doctor` reports legacy desks and split risk; its docs pointer names this
section and `kettle migrate --help`. A setsweep-only desk is a `hint` and the
command still exits 0, because that desk is the supported dual-read install.
Both directories at once is `FAIL`. (verified: `legacy-migration` doctor row ran green → exit 0; split-desk wording kettle/cli.py:549)

**Sync tip:** exclude `.kettle/runtime/` from file-sync tools so the queue/chatlog/snapshots
do not race. Durable charter/memory files under `.kettle/` may sync normally. See
[`ARCHITECTURE.md`](./ARCHITECTURE.md). (verified: runtime/ is the volatile dir — kettle/server.py:670, kettle/kettle_watch.py:125–126; ARCHITECTURE.md exists)

## Notes for the maintainer

- **One `kettle` on PATH** is the rule; `~/.kettle-venv` is conventional, not required — see above. (verified: PATH logic kettle/cli.py:300–374)
- **Layout is the `kettle/` package** with `static/` and `kits/` as package data.
  `APPDIR` resolves via `importlib.resources.files()` (PyInstaller still uses `_MEIPASS`). (verified: APPDIR resolution kettle/server.py:60–72; package data pyproject.toml:59–64)
- **Version** is single-sourced in `pyproject.toml`, exposed as `kettle.__version__`,
  and reported by `GET /api/ping` and `kettle --help`. (verified: version 0.2.0 pyproject.toml:7; importlib.metadata read kettle/__init__.py:38; ping route server.py:2074; --help kettle_main.py:136–141)
- **Editable and wheel installs are both supported** for serving the UI; editable remains
  the contributor path. (verified: package data ships UI assets — pyproject.toml:59–64)
- **`kettle doctor` is read-only** — it never creates desks, rewrites settings, or probes
  port `4242`. (verified: read-only kettle/cli.py:179,736; no-4242 :223,677; ran → all green)
- **PyPI placeholder upload** (reserve the `kettle` name with a minimal 0.0.1) remains a
  follow-up until publish credentials are confirmed in this environment. DRAFT — needs maintainer check: PyPI state is external
