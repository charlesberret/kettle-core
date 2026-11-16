# Kettle Core roadmap

Kettle is a local-first review instrument for human-agent work. Agents prepare
and propagate; the user reads and rules. The roadmap protects that division of
labor while making the instrument easier to install, trust, and extend.

The public product and repository map lives at
[charlesberret/kettle](https://github.com/charlesberret/kettle). This document
covers the core only.

## Current baseline

- Python 3.11+ standard-library runtime
- First-class CLI and reference browser desk
- Localhost API with explicit core, API, and desk-schema identity
- Durable `.kettle/` desks with non-destructive `.setsweep/` fallback
- Curator adapters for Claude, Codex, Gemini, and Grok CLIs
- Project-root file fence, deterministic founding survey, lineage, egress, and
  mechanical close helpers
- VS Code/Cursor and macOS consumers validated through compatibility manifests

Kettle remains pre-1.0. The desk format and API are versioned, but the integer
contracts are still at `0`.

## Now: trustworthy public alpha

### Installation

- ~~Restructure the flat modules into a package with bundled `static/` and `kits/`
  resources~~ (done — wheel serves the browser UI; editable remains the contributor path).
- ~~Wheel and pipx-style install verification in CI (package layout + server
  smoke).~~ (shipped — `.github/workflows/test.yml` `package-install` job: wheel
  contents audit, clean-venv install + `kettle --help`/import/doctor smoke, and an
  ephemeral-port server boot hitting `GET /`, `/api/ping`, `/api/kits`.)
- ~~Expanded `kettle doctor`: provider CLI resolve, registry/desk integrity,
  runtime discovery, legacy `.setsweep/` hints~~ (shipped — see `doctor_checks()` /
  `install_doctor_checks()` / `desk_doctor_checks()` / `runtime_doctor_checks()` in
  `cli.py` and INSTALL.md; metrics beacons for `doctor` itself remain a follow-up).
- Reserve the PyPI name `kettle` with a minimal placeholder upload when publish
  credentials are available.

### Security

- ~~Add explicit Host and Origin validation to the localhost HTTP surface.~~
- ~~Design a per-boot authentication token shared through the local discovery
  record.~~ (shipped: `X-Kettle-Token` + Host/Origin; [`docs/AUTH-TOKEN.md`](./docs/AUTH-TOKEN.md))
- ~~Replace any provider permission that is only prompt-fenced with an enforceable
  process or filesystem boundary where the host permits it.~~ (opt-in containment ships
  via `kettle.sandbox` macOS Seatbelt profile when `curator.sandbox.enabled: true`; not
  fenced by default; reports `unmeasured` until measured under wrapper).
- Keep remote and multi-user serving out of scope until there is a separate
  threat model.

### Migration

- ~~Add an explicit, dry-run-first `kettle migrate` command for `.setsweep/` desks
  and legacy user registries.~~ (`kettle migrate` / `--apply`; see INSTALL.md)
- Never maintain two writable desks for one project (migrate refuses split desks).
- Publish a deprecation window before removing the old command aliases or
  process identity.

## Now: founding initiation (P1–P5)

- ~~Founded = `PROJECT.md` and a content queue entry (not the proposal stub alone).~~
- ~~Deterministic survey cites git activity and mtimes.~~
- ~~Founding sentence required at add; quoted first in the charter.~~
- Interview is a conversation (one mission question); sitting must not paint a
  confirmation-card form. Leftover card CSS/parser is cleanup.
- ~~Four-heading proposal diet; Found lands on the first brief in the editor;
  cut `founding-answers.md`.~~

## Now: themes and the CLI sitting editor

- Marquee **Kettle** theme pack plus bundled alternatives under `static/themes/`.
- User-installable theme packs (shared by CLI and eventually web/desktop loaders).
- Built-in **CLI TUI editor** with stdlib syntax coloring (`kettle open` / `edit`).
- Deepen language tokenizers and wire web `renderBack` to the same role map.
- Desktop continues to ship the core sitting (bundled themes in Appearance);
  load file-based custom packs into the web UI as a follow-on.

## Next: reliable release surfaces

- Stabilize the API and desk schemas at version `1` only after their contracts
  are documented and exercised by real adapters.
- Finish packaged VS Code/Cursor and desktop smoke tests against exact core
  provenance.
- Keep the changelog and release checklist current with compatibility,
  security, third-party notices, source archives, and clean-tree gates.
- ~~Validate a complete stranger path: install, found a real desk, review an
  entry, and close a sitting without maintainer help.~~ Proven:
  `tools/stranger_sitting.py` walks register→interview→propose→found→
  approve→comment→sweep→close on an ephemeral port with isolated state,
  runs against the installed wheel in CI, and exits 0 (see docs/RELEASE.md).

## Later: evidence-led expansion

- Improve watch support with native filesystem notifications.
- Extract a shared client only when a second TypeScript adapter needs it.
- Build an Obsidian adapter when a concrete writing or knowledge workflow is
  ready to dogfood.
- Add a narrow MCP bridge only for model-host tools over the same desk. It
  should not replace the CLI or full sitting.
- Consider remote or multi-user operation only after authentication, tenant
  isolation, desk ownership, and session ownership are designed together.

## Permanent product invariants

1. The desk is ordinary, inspectable files.
2. Viewports depend on the core; the core never imports viewports.
3. Approve is a bookmark, not an outward action.
4. Sweep applies rulings and restocks under explicit policy.
5. Egress stages; Kettle does not silently transmit.
6. Unattributed edits remain unattributed.
7. Provider credentials stay with the provider CLI.
8. Background actors expose health instead of failing silently.
9. Breaking API or desk changes advance a contract version and ship with a
   migration story.

Detailed pre-rename engineering briefs remain under
[`docs/briefs/`](./docs/briefs/) as historical design evidence. Their status
frontmatter is not the current public roadmap.
