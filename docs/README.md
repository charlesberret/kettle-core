# Documentation index

Every documentation file in this repository, what it is for, and whether its claims
were checked against the live tree. Verdicts:

- **VERIFIED** — spot-checked against the code or tree named in the citation.
- **DRAFT** — not current truth by its own declaration, or not verifiable from the
  public tree alone.

**Agents:** [`AGENTS.md`](../AGENTS.md) is the entry point — what Kettle is,
requirements, try-it, and the write-box/run-critical boundaries.
[`CLAUDE.md`](../CLAUDE.md) carries the conventions: architecture summary,
module map, run-critical files, and invariants for working in this repo.

**Test-suite health at index time:** `python3 -m pytest -q` → 797 passed, 127
subtests (serial suite; ~3 min).

---

## For users

| Doc | What it is | Verdict |
|-----|------------|---------|
| [`README.md`](../README.md) | Product intro, quickstart, desk diagram, CLI list | VERIFIED — commands exist in `kettle/cli.py`; port 4242 is `server.py:143` `DEFAULT_PORT`; bare `kettle` execs kettle-tui per `kettle_main.py:98` |
| [`INSTALL.md`](../INSTALL.md) | Install paths (venv, binary, wheel, contributor), one-`kettle`-on-PATH rule, Setsweep migration | VERIFIED — `doctor`/`migrate`/`refresh-briefs` subparsers in `cli.py:1308–1386`; `tools/build-binary.sh` and `packaging/kettle.spec` exist; `projects.example.json` ships in package data |
| [`SECURITY.md`](../SECURITY.md) | Private reporting channel; stated boundaries (loopback, fence, single-user) | VERIFIED — boundaries match `server.py` bind/`safe_path` and `ARCHITECTURE.md` invariants |
| [`CHANGELOG.md`](../CHANGELOG.md) | Release notes; separate integer contract versions | VERIFIED — Unreleased claims spot-checked (e.g. `kettle/kits/policies/gemini-interview.toml` exists; `static/ui-copy.js` confirmed deleted) |
| [`ROADMAP.md`](../ROADMAP.md) | Phased plan and permanent product invariants | VERIFIED — struck items confirmed shipped (CI `package-install` job in `.github/workflows/test.yml:56`; `kettle migrate` dry-run default in `cli.py`) |
| [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) | Licenses for bundled assets | VERIFIED — `marked.min.js`, `purify.min.js`, `fonts/` all present in `kettle/static/` |
| [`LICENSE`](../LICENSE) | MIT license | VERIFIED — matches `pyproject.toml` `license = "MIT"` |

## For contributors

| Doc | What it is | Verdict |
|-----|------------|---------|
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | Dev setup, repo-fit table, PR expectations | VERIFIED — one stale filename, see Drift suspects |
| [`CLAUDE.md`](../CLAUDE.md) | Agent entry point: module map, run-critical files, invariants | VERIFIED — module list and port match `kettle/`; run-critical table matches `docs/ENGINEERING.md` |
| [`AGENTS.md`](../AGENTS.md) | Runtime-neutral agent entry: what Kettle is, requirements, try-it, write-box and run-critical boundaries — every claim carries an inline `verified:`/`DRAFT` tag | VERIFIED — tags spot-checked against the tree it cites |
| [`ARCHITECTURE.md`](../ARCHITECTURE.md) | Public source of truth: thesis, desk-is-files, tool tiers, founding state machine, invariants | VERIFIED — tier claims match `runtime.TOOL_TIERS`; one broken link, see Drift suspects |
| [`docs/ENGINEERING.md`](./ENGINEERING.md) | Test/CI/debugging discipline; run-critical list | VERIFIED — serial suite rationale matches `tests/`; `tools/check_family.py` exists |
| [`docs/REVIEW.md`](./REVIEW.md) | Briefing for a full-tree review of current form | VERIFIED — one stale debt claim, see Drift suspects |
| [`docs/LEXICON.md`](./LEXICON.md) | Controlled vocabulary (generated from `kettle/kits/_lexicon.json`) | VERIFIED — generator `tools/render-lexicon-doc.py` and linter `tools/lint-lexicon.py` exist; `_lexicon.json` present |
| [`docs/UI.md`](./UI.md) | Type hierarchy, buttons, urgency, shared-copy workflow, UI debug mode | VERIFIED — role tokens and `data-uic*` binding match `static/index.html`; copy workflow matches `uicopy.py`. Retired examples flagged below |
| [`docs/UI-STRUCTURE.md`](./UI-STRUCTURE.md) | Sitting regions, modes, interaction model, viewport projections | VERIFIED — DOM anchors (`#queue`, `#ritual`, `#desk-brief`, `#chatwrap`) exist in `index.html`; one stale filename below |
| [`docs/THEMES.md`](./THEMES.md) | Theme packs, glaze family, custom user packs, CLI/web projections | VERIFIED — pack list matches `static/themes/`; drift guard `tests/test_palette.py` exists. Dead `.inbox/` pointer below |
| [`kettle/kits/README.md`](../kettle/kits/README.md) | Kit system: five kinds, prompts, tools slot, user-kit layering | VERIFIED — `writing/code/records/knowledge/inbox` JSONs present in `kettle/kits/` |
| `kettle/kits/_base.md`, `frameworks/*.md`, `prompts/*.md`, `skills/*/SKILL.md` | The shipped prompt corpus the curator reads | VERIFIED — files present; prompt corpus is runtime data, not prose documentation |
| [`kettle/static/themes/README.md`](../kettle/static/themes/README.md) | Theme-pack JSON schema (`schema_version: 1`) | VERIFIED — schema keys match shipped packs; private path flagged below |
| [`kettle/static/kettle-design-tokens.md`](../kettle/static/kettle-design-tokens.md) | Brand palette handoff for design work | VERIFIED — consistent with `kettle-palette.json` / `docs/THEMES.md` |
| [`tests/README.md`](../tests/README.md) | What each test module covers | VERIFIED — every named `test_*.py` exists under `tests/` |
| [`tools/judge/README.md`](../tools/judge/README.md) | Versioned rubrics + headless scenario judge (`tools.judge run/verify`) | VERIFIED — package, `rubrics/sitting.md`, and fixtures present |
| `tools/judge/rubrics/sitting.md` | Scoring rubric | DRAFT — self-declared template; body carries `TODO(patron)` markers, per `tools/judge/README.md` |
| `tools/judge/fixtures/**` | Synthetic desk trees for judge scenarios | n/a — test fixtures, not documentation |

## For viewport authors and operators

| Doc | What it is | Verdict |
|-----|------------|---------|
| [`API.md`](../API.md) | The localhost HTTP + NDJSON contract: guards, tool tiers, route tiers, error envelope | VERIFIED — shapes match `server.py` dispatch, `uicopy.payload`, `runtime.PROVIDER_CAPABILITIES` (claude/cli/chatgpt/gemini/grok rows identical) |
| [`docs/SITTING-FLOWS.md`](./SITTING-FLOWS.md) | Order of calls and derived state for attach/select/ritual/founding/sweep/chat; TUI conformance marks | VERIFIED — routes and error codes match `server.py`; `mutate=0`, `founding: true`, and `busy` behaviors confirmed in code |
| [`docs/PLATFORMS.md`](./PLATFORMS.md) | Viewport capability levels and the shared founding state machine | VERIFIED — consistent with `API.md` founding section and `SITTING-FLOWS.md` |
| [`docs/AUTH-TOKEN.md`](./AUTH-TOKEN.md) | Per-boot `X-Kettle-Token` design record and threat model | VERIFIED — `secrets.token_urlsafe(32)` at `server.py:3353`, `hmac.compare_digest` at `server.py:1975`, meta-tag injection + `peer_is_own_user` at `server.py:206/2018`. Private id flagged below |
| [`docs/REPOSITORIES.md`](./REPOSITORIES.md) | Repo ownership, contract integers, cross-repo change order | VERIFIED — `api_version`/`desk_schema_version` fields match `kettle/kettle_contract.py:33-34` |
| [`docs/HOME.md`](./HOME.md) | Short product-family map and star target | VERIFIED — consistent with `REPOSITORIES.md` ownership table |
| [`docs/RELEASE.md`](./RELEASE.md) | Core release checklist (source, package, manual dogfood) | VERIFIED — `tools/check_family.py --require-clean` and `kettle_contract.py` exist as named |

## Historical record

| Doc | What it is | Verdict |
|-----|------------|---------|
| [`docs/briefs/README.md`](./briefs/README.md) + `01–23*.md` | Setsweep-era engineering work packages | DRAFT — self-declared "historical design evidence… frontmatter is not the current public roadmap"; verify any premise against the live tree before reuse |

## Not in a fresh clone

These directories exist in the maintainer's working tree but are gitignored or
untracked; they are not part of the published documentation surface:

- `ollama/` — Ollama persona pack, gitignored ("local forever" per `.gitignore`)
- `curators/` — curator host config, gitignored until ready to publish
- `.inbox/`, `.local/` — private coordination/design notes, gitignored

---

## Doc gaps

- **No desk-format reference.** The `.kettle/` file shapes (queue entries,
  `PROJECT.md`, `DESK-PROPOSAL.md`, `runtime/` files) are spread across
  `README.md`, `ARCHITECTURE.md`, `API.md`, `SITTING-FLOWS.md`, and the kits
  README. `desk_schema_version` in `kettle/kettle_contract.py` has no single
  spec to version against; a `DESK-FORMAT.md` would be the natural home.
- **No operator doc for `kettle-watch`.** The inbox intake watcher (schedule,
  seen-set, `watch-health.json` beacon, failure modes) is described only inside
  `kettle/kits/README.md`; nothing tells an operator how to install or monitor it.
- **No troubleshooting/FAQ.** `kettle doctor` rows already point at doc sections,
  but no doc collects failure modes and their fixes in one place.
- **Surface hazard:** an untracked `intel/` directory sits in the maintainer's
  working tree and is not covered by `.gitignore` (`git status` lists it as
  `??`); an indiscriminate `git add -A` would publish its contents.

## Drift suspects

Claims in existing docs that contradict the live tree. Listed for repair, not
edited here.

- `ARCHITECTURE.md:148` — "Further reading" links `./kits/README.md`, which does
  not exist at repo root; the file is `kettle/kits/README.md` (README.md:110
  links it correctly).
- `CONTRIBUTING.md:44` — names `static/ui-copy.js` as core-owned; that file was
  deleted (`docs/UI.md:137`, `CHANGELOG.md` Unreleased). Canonical source is
  `kettle/static/ui-copy.json`; `GET /ui-copy.js` renders it per request
  (`server.py:2036`).
- `docs/UI-STRUCTURE.md:237` — "sitting copy from `static/ui-copy.js` only" —
  same deleted file. The route `/ui-copy.js` is real; the committed file is not.
- `docs/REVIEW.md:60-63` — "Known sitting debt (P4): `static/index.html` still
  contains confirmation-card parser/CSS." A search of `index.html` finds no
  confirmation-card machinery — only the unrelated `#sweepconfirm` modal and the
  re-found offer card. The debt appears paid; the briefing lags.
- `docs/UI.md:65` — Title-Case examples cite "Desk Confirmation Card" and "Found
  Desk"; no such card exists in the sitting, and `Found Desk` is a retired
  control label per `docs/LEXICON.md` (the control reads Approve in both states).
- `docs/THEMES.md:52` — points readers to `.inbox/…` for the glaze body-pack
  story, but `.inbox/` is gitignored; a clone reader hits a dead path.
- `docs/AUTH-TOKEN.md:6` — carries a parenthesized private tracker id;
  `docs/RELEASE.md` requires public docs to hold no maintainer-only state.
- `kettle/static/themes/README.md:13` — names the maintainer's private
  palette-promotion script path inside a tracked public file; `docs/THEMES.md`
  itself notes that pipeline lives outside this repository.
