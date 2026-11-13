# Core release checklist

The family-wide release definition lives in the
[Kettle product home](https://github.com/charlesberret/kettle/blob/main/docs/reference/release-gates.md).
This checklist covers the core artifact.

## Source release

- [x] `python3 -m pytest` passes serially.
  Pass: `python3 -m pytest -q --tb=line`
  Host: release machine (macOS arm64)
  Date: 2026-11-13
  ```
  797 passed, 127 subtests passed in 157.29s (0:02:37)
  EXIT:0
  ```
- [ ] `python3 tools/check_family.py --require-clean` passes with supported
  adapter checkouts. (needs clean tree — local core tree dirty during sprint; CI family job runs on push)
- [x] `git diff --check` is clean.
  Pass: `git diff --check`
  Host: release machine (macOS arm64)
  Date: 2026-11-13
  ```
  (clean, exit 0)
  ```
- [ ] `kettle/kettle_contract.py` matches the documented API and Desk behavior. (contract integers API_VERSION = 0 and DESK_SCHEMA_VERSION = 0 match API.md; formal contract check queued at integrate)
- [ ] The changelog names compatibility, migration, and security changes. (names API 0/desk schema 0 compatibility, kettle migrate/legacy fallback, and folder agent-config isolation/peer check/symlink security; formal review pass at integrate)
- [ ] Public documentation contains no private topology or maintainer-only
  operational state. (public-surface scan verified by F1; pending commit verification)

## Python package

- [ ] Build sdist and wheel from a clean tagged tree. (needs a tagged tree — tag is the maintainer's)
- [ ] Audit package contents for `static/`, kits, notices, and accidental local
  files. (needs the wheel build queued at integrate)
- [ ] Install the wheel in a clean virtual environment without the source tree
  on `sys.path`. (needs the wheel build queued at integrate)
- [ ] Run `kettle doctor`, `kettle --help`, and a loopback ping. (needs the clean-venv wheel install queued at integrate)
- [ ] Verify both canonical commands and any promised legacy aliases. (needs the clean-venv wheel install queued at integrate)
- [ ] Test the oldest supported Python and a current Python on macOS and Linux. (Linux leg runs in CI after push; Python 3.11 and 3.14 macOS legs queued at integrate)

## Manual behavior

- [ ] Register a clean project. (needs the stranger sitting script queued for end-to-end #1 at 14:55)
- [ ] Complete founding and inspect the generated Desk. (needs the stranger sitting script queued for end-to-end #1 at 14:55)
- [ ] Review, comment, approve, and sweep one entry. (needs the stranger sitting script queued for end-to-end #1 at 14:55)
- [ ] Confirm approval alone did not apply or transmit work. (needs the stranger sitting script queued for end-to-end #1 at 14:55)
- [ ] Confirm legacy registry and `.setsweep/` fallback do not create split
  writable state. (needs the second stranger scenario queued at integrate)
- [ ] Inspect staged egress and verify no outward transmission occurred. (needs the stranger sitting script queued for end-to-end #1 at 14:55)

Kettle has no phone-home analytics. Release evidence is local test output,
package contents, and an explicit dogfood record.
