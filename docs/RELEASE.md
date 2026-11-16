# Core release checklist

The family-wide release definition lives in the
[Kettle product home](https://github.com/charlesberret/kettle/blob/main/docs/reference/release-gates.md).
This checklist covers the core artifact.

Each Pass block names the commit the evidence ran against. Anything checked
before the final release-candidate HEAD is rehearsal evidence and is rerun at
the tagged RC.

## Source release

- [x] `python3 -m pytest` passes serially.
  Pass: `.venv/bin/python -m pytest -q` (editable install, matching CI's `pip install -e '.[dev]'`)
  Host: release machine (macOS arm64), clean worktree
  Commit: `0ba2273`
  Date: 2026-11-13
  ```
  827 passed, 1 skipped, 127 subtests passed in 176.16s (0:02:56)
  ```
  A bare checkout without dist metadata fails
  `test_install_doctor_green_when_one_install_loads`; that is the install
  check working, not a code bug — CI installs editable first.
- [x] `python3 tools/check_family.py --require-clean` passes with supported
  adapter checkouts.
  Pass: `python3 tools/check_family.py --require-clean --desktop <kettle-desktop> --vscode <kettle-vscode>`
  Host: release machine (macOS arm64), clean detached worktree (the working
  tree holds untracked maintainer drafts, which the gate now counts — it is
  doing its job)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  contracts core(api=0, desk=0)
    desktop  api=[0], desk=[0] => compatible
    vscode   api=[0], desk=[0] => compatible
  exit=0
  ```
  The gate runs `git status --porcelain --untracked-files=all` so a
  `status.showUntrackedFiles=no` config cannot hide a dirty tree
  (regression test: `test_untracked_files_hidden_by_git_config_still_fail_require_clean`).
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
  Pass: read of `CHANGELOG.md` `[0.2.0]` section
  Host: release machine (macOS arm64)
  Commit: `438f96b` (section reworked at `b88fa71`)
  Date: 2026-11-13
  ```
  § Compatibility: "API 0, desk schema 0, no compatibility change"
  § `kettle migrate`: dry-run-first migration of .setsweep/ desks → .kettle/
  § Security subsection: folder agent-config isolation, peer check, symlink
    checks (carried under Changed → Security); curator write-fence is opt-in
    and measured by tools/fence_probe.py
  ```
- [x] Public documentation contains no private topology or maintainer-only
  operational state.
  Pass: `git ls-files | xargs grep -l` for owner paths, internal issue
  identifiers and house terms
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  only hit: tools/judge rubric template's literal TODO(patron) markers —
  a shipped template placeholder asserted by tests/test_judge.py
  ```
- [x] Rendered-markdown sanitization holds against a standard payload set.
  Pass: node harness loading the exact vendored `marked.min.js` +
  `purify.min.js`, piped through the same `purifyHtml` config as
  `kettle/static/index.html`
  Host: release machine (macOS arm64)
  Commit: `438f96b` (vendored pins)
  Date: 2026-11-13
  ```
  16 payloads (12 classic + 4 extras) through the vendored pipeline:
  0 script vectors survive, direct or via marked; all on* handlers stripped
  ```
  Confirmed in a real browser by `tools/xss_browser.py` (headless Chrome,
  isolated profile, verbatim `MD_PURIFY`/`purifyHtml` sliced from index.html):
  ```
  payloads rendered: 16/16 · script vectors fired: 0
  · resource errors (benign): 1 · data-on-img carve-out intact: True
  PASS: 0 vectors fired through the vendored purify pipeline
  ```
  Host: release machine (macOS arm64, Chrome headless)
  Commit: `f28be26`

## Python package

- [x] Build sdist and wheel from a clean tree. (real tag remains the maintainer's;
  the path was proven twice: a throwaway tag inside a `git clone --local` copy at
  `700f7c1`, and a `git archive` build of `1ff8067`)
  Pass: `git archive --format=tar.gz -o kettle-tip.tar.gz bcf95e6` → unpack → `python -m build`
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  Successfully built kettle-0.2.0.tar.gz and kettle-0.2.0-py3-none-any.whl
  ```
- [x] Audit package contents for `static/`, kits, notices, and accidental local
  files.
  Pass: `zipfile namelist()` on the `1ff8067` wheel (unchanged file set at
  `bcf95e6` — rebuild produced the same artifact names/counts)
  Host: release machine (macOS arm64)
  Commit: `1ff8067`
  Date: 2026-11-13
  ```
  static=28 kits=31
  FORBIDDEN: none
  ```
- [x] Install the wheel in a clean virtual environment without the source tree
  on `sys.path`.
  Pass: `python3 -m venv wv2 && wv2/bin/pip install dist2/kettle-0.2.0-py3-none-any.whl`
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  import kettle -> .../wv2/lib/python3.15/site-packages/kettle/__init__.py
  ```
- [x] Run `kettle doctor`, `kettle --help`, and a loopback ping.
  Pass: wheel venv, neutral cwd
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  kettle 0.2.0 (api 0, desk schema 0)
  doctor: all checks green
  ```
  (`doctor` first reported a stale discovery record left by a sprint test
  server killed with SIGKILL; deleting `~/.cache/kettle/server.json` — per-boot
  state — returned all checks green.)
- [x] Verify both canonical commands and any promised legacy aliases.
  Pass: `[project.scripts]` aliases (`kettle`, `kettle-web`) resolve in the wheel
  venv — same install as the doctor run above (re-verified on the `bcf95e6`
  wheel: `kettle --version` → `kettle 0.2.0 (api 0, desk schema 0)`).
- [x] Run the scripted stranger sitting against the installed wheel.
  Pass: `<venv>/bin/python <tmp>/stranger_sitting.py` (script copied out of the
  tree; `import kettle` resolved to `.../site-packages/kettle/__init__.py`;
  cwd outside the repo; full run logged: all ten STRANGER OK lines, exit 0)
  Host: release machine (macOS arm64)
  Commit: `bcf95e6` (wheel built from `git archive` of the same commit)
  Date: 2026-11-13
  ```
  STRANGER OK register — project=stranger
  STRANGER OK approve — e-alpha bookmarked; tree hash unchanged; egress empty
  STRANGER OK sweep — e-alpha archived; comment consumed
  STRANGER OK close — desk reads founded; .kettle only
  ```
- [x] Test the oldest supported Python and a current Python on macOS. (Linux leg runs in CI after push — maintainer's)
  Pass: `python -m pytest -q` in the clean worktree at `cb77078`
  Host: release machine (macOS arm64)
  Commit: `cb77078`
  Date: 2026-11-13
  ```
  python3.15.2 (primary): 826 passed, 1 skipped, 127 subtests in 170.18s
  python3.11 (uv-managed):  826 passed, 1 skipped, 127 subtests in 171.48s
  ```

## Manual behavior

- [x] Register a clean project; complete founding and inspect the generated Desk.
  Pass: `python3 tools/stranger_sitting.py`
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  STRANGER OK register — project=stranger
  STRANGER OK interview
  STRANGER OK propose
  STRANGER OK found — 3 content entries
  STRANGER OK close — desk reads founded; .kettle only
  ```
- [x] Review, comment, approve, and sweep one entry.
  Pass: `python3 tools/stranger_sitting.py` (same run)
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  STRANGER OK comment
  STRANGER OK approve — e-alpha bookmarked
  STRANGER OK sweep — e-alpha archived; comment consumed
  ```
- [x] Confirm approval alone did not apply or transmit work.
  Pass: `python3 tools/stranger_sitting.py` (same run)
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  STRANGER OK approve — e-alpha bookmarked; tree hash unchanged; egress empty
  ```
  (Scope: unchanged regular-file bytes outside the desk and no staged outbound
  memo — the script does not observe live sockets.)
- [x] Confirm legacy registry and `.setsweep/` fallback do not create split
  writable state.
  Pass: `python3 tools/stranger_setsweep.py`
  Host: release machine (macOS arm64)
  Commit: `0ba2273`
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
- [x] Inspect staged egress and verify no outward transmission occurred.
  Pass: `python3 tools/stranger_sitting.py` (same run, and the wheel run)
  Host: release machine (macOS arm64)
  Commit: `bcf95e6`
  Date: 2026-11-13
  ```
  STRANGER OK approve — e-alpha bookmarked; tree hash unchanged; egress empty
  ```

- [x] Literal INSTALL.md walkthrough, scripted. `tools/stranger_install.py`
  walks the "To use Kettle" table end to end — throwaway HOME, curated PATH
  (no stray `kettle`/`kettle-tui`), a stub `cli` curator for the founding
  interview, explicit non-4242 port — at `ec4af51` code state:

  ```
  STRANGER OK venv + pip install -e .
  STRANGER OK  kettle --version → kettle 0.2.0 (api 0, desk schema 0)
  STRANGER OK kettle doctor — all rows green
  STRANGER OK kettle projects — ran (no desks yet)
  STRANGER OK kettle add — registered under fake HOME
  STRANGER OK kettle found — stub curator seeded the desk
  STRANGER OK kettle-web on :49789 — /api/ping 200 with discovery token
  STRANGER OK GET / — real sitting page
  STRANGER OK SIGTERM — server down; doctor reaped the stale discovery record
  STRANGER OK close — literal INSTALL walk complete; no port 4242 touched
  ```

  The founding leg uses the stub curator (provider `cli`), so a
  real-curator interactive found is still a maintainer run — every other
  step is the literal INSTALL.md command line.

Kettle has no phone-home analytics. Release evidence is local test output,
package contents, and an explicit dogfood record.
