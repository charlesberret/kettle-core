# Core release checklist

The family-wide release definition lives in the
[Kettle product home](https://github.com/charlesberret/kettle/blob/main/docs/reference/release-gates.md).
This checklist covers the core artifact.

Each Pass block names the commit the evidence ran against. Anything checked
before the final release-candidate HEAD is rehearsal evidence and is rerun at
the tagged RC.

## Source release

- [x] `python3 -m pytest` passes serially.
  Pass: `.venv/bin/python -m pytest -q --tb=line` (editable install, matching CI's `pip install -e '.[dev]'`)
  Host: release machine (macOS arm64), clean worktree
  Commit: `6e163b4`
  Date: 2026-11-13
  ```
  811 passed, 1 skipped, 127 subtests passed in 152.11s (0:02:32)
  ```
  A bare checkout without dist metadata fails
  `test_install_doctor_green_when_one_install_loads`; that is the install
  check working, not a code bug — CI installs editable first.
- [x] `python3 tools/check_family.py --require-clean` passes with supported
  adapter checkouts.
  Pass: `python3 tools/check_family.py --require-clean --desktop <kettle-desktop> --vscode <kettle-vscode>`
  Host: release machine (macOS arm64), clean worktree (core detached, clean; both
  siblings clean)
  Commit: `6e163b4`
  Date: 2026-11-13
  ```
  contracts core(api=0, desk=0)
    desktop  api=[0], desk=[0] => compatible
    vscode   api=[0], desk=[0] => compatible
  exit=0
  ```
  Note: the checker exits 2 with no sibling checkouts beside it — by design;
  the CI `family` job provides them.
- [x] `git diff --check` is clean.
  Pass: `git diff --check`
  Host: release machine (macOS arm64)
  Commit: `438f96b`
  Date: 2026-11-13
  ```
  (clean, exit 0)
  ```
- [x] `kettle/kettle_contract.py` matches the documented API and Desk behavior.
  Pass: `python3 tools/check_contract.py`
  Host: release machine (macOS arm64)
  Commit: `083ded4`
  Date: 2026-11-13
  ```
  OK   contract integers API_VERSION=0 DESK_SCHEMA_VERSION=0
  OK   identity() single-source api_version<-API_VERSION desk_schema_version<-DESK_SCHEMA_VERSION
  OK   /api/ping advertises identity() server.py spreads kettle_contract.identity()
  OK   API.md "api_version" claims 0 at line(s) 33
  OK   API.md "desk_schema_version" claims 0 at line(s) 34
  exit=0
  ```
  (The checker fails on a contradicting integer or silence — rerun it after
  any API.md contract-text change.)
- [x] The changelog names compatibility, migration, and security changes.
  Pass: read of `CHANGELOG.md` Unreleased section
  Host: release machine (macOS arm64)
  Commit: `438f96b` (section reworked at `b88fa71`)
  Date: 2026-11-13
  ```
  § Compatibility: "API 0, desk schema 0, no compatibility change"
  § `kettle migrate`: dry-run-first migration of .setsweep/ desks → .kettle/
  § Security subsection: folder agent-config isolation, peer check, symlink
    checks (carried under Changed → Security)
  ```
- [x] Public documentation contains no private topology or maintainer-only
  operational state.
  Pass: tracked-tree grep for owner paths, internal identifiers and house
  terms (plus F1's per-file scan of the dirty-doc set before commit)
  Host: release machine (macOS arm64)
  Commit: `438f96b`
  Date: 2026-11-13
  ```
  no matches in tracked files (only untracked __pycache__ bytecode matched)
  ```

## Python package

- [ ] Build sdist and wheel from a clean tagged tree. (no tag — the tag is the maintainer's; rehearsal build at `e0a08b7` produced `kettle-0.2.0.tar.gz` + `kettle-0.2.0-py3-none-any.whl`, rehearsal logs sit with the maintainer; rebuild at final RC HEAD queued)
- [ ] Audit package contents for `static/`, kits, notices, and accidental local
  files. (rehearsal at `e0a08b7`: wheel 28 static + 31 kits entries, sdist 30 + 37, no `.coverage`, `.local` or `intel` entries — rehearsal logs sit with the maintainer; rerun at final RC HEAD queued)
- [ ] Install the wheel in a clean virtual environment without the source tree
  on `sys.path`. (rehearsal at `e0a08b7`: clean venv, `kettle_contract.core_version() == kettle.__version__`, bundled resources readable — rehearsal logs sit with the maintainer; rerun at final RC HEAD queued)
- [ ] Run `kettle doctor`, `kettle --help`, and a loopback ping. (rehearsal at `e0a08b7`: all three green; ephemeral-port `/api/ping` returned version 0.2.0, API 0, desk schema 0 — rehearsal logs sit with the maintainer; rerun at final RC HEAD queued)
- [ ] Verify both canonical commands and any promised legacy aliases. (rehearsal at `e0a08b7`: all `[project.scripts]` aliases resolve in the venv — rehearsal logs sit with the maintainer; rerun at final RC HEAD queued)
- [ ] Test the oldest supported Python and a current Python on macOS and Linux. (rehearsal at `e0a08b7`: python3.14 leg PASS, python3.15.2 primary PASS — rehearsal logs sit with the maintainer; python3.11 absent on this machine → held; Linux leg runs in CI after push — maintainer's)

## Manual behavior

- [ ] Register a clean project. (scripted stranger sitting — rehearsal exit 0 at `e0a08b7`, `STRANGER OK register`; final-HEAD rerun queued — script changed at `6e163b4`)
- [ ] Complete founding and inspect the generated Desk. (rehearsal exit 0 at `e0a08b7`, `STRANGER OK found — 3 content entries`; final-HEAD rerun queued)
- [ ] Review, comment, approve, and sweep one entry. (rehearsal exit 0 at `e0a08b7`, `STRANGER OK comment` / `STRANGER OK sweep`; final-HEAD rerun queued)
- [ ] Confirm approval alone did not apply or transmit work. (rehearsal exit 0 at `e0a08b7`, `STRANGER OK approve — e-alpha bookmarked; tree hash unchanged; egress empty`; final-HEAD rerun queued)
- [x] Confirm legacy registry and `.setsweep/` fallback do not create split
  writable state.
  Pass: `python3 tools/stranger_setsweep.py`
  Host: release machine (macOS arm64)
  Commit: `1e86ce1`
  Date: 2026-11-13
  ```
  STRANGER OK legacy-found — found via .setsweep/ fallback; .kettle never created
  STRANGER OK register-adopts — .setsweep/ desk adopted in place; no .kettle/ created
  STRANGER OK split-prefers-kettle — desk_dir prefers .kettle/; .setsweep queue unread
  STRANGER OK doctor-split — doctor FAILs the split desk (exit 1)
  STRANGER OK migrate-dry — plan printed; nothing written
  STRANGER OK migrate-blocked — --apply refused the whole plan; nothing written
  STRANGER OK migrate-apply — 2 desks renamed, ledger rewrite, registry+settings move applied
  STRANGER OK close — one writable desk per project; no .setsweep anywhere
  ```
  (Found and fixed in the sprint: `register` used to create `.kettle/`
  beside `.setsweep/` — a real split. `register_project` now seeds through
  `desk_dir()`; a relative `root` like `.` is stored resolved so the desk
  cannot drift with the caller's cwd.)
- [ ] Inspect staged egress and verify no outward transmission occurred. (rehearsal exit 0 at `e0a08b7`, egress staging asserted empty at approve; final-HEAD rerun queued)

Kettle has no phone-home analytics. Release evidence is local test output,
package contents, and an explicit dogfood record.
