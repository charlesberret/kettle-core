# Kettle architecture

How the product is shaped today. Longer private design notes may exist outside the
published tree; **this file is the public source of truth** for clone readers and new
contributors.

## Thesis

Kettle is a **review instrument**. Agents prepare and propagate; the human reviewer
(the *user*) reads and rules. Context is paid for once by a per-project *curator* and
delivered pre-packed (the *brief*). Rulings are applied outward mechanically by a
*sweep*. Nothing asks the user to re-derive what an agent already knows; nothing lets
an agent rule on what is the user’s to rule.
DRAFT — needs maintainer check: "paid for once", "pre-packed", "mechanically", and
the agent/user ruling split are design intent, not directly checkable; the named
mechanisms exist (curator adapter `kettle/curator.py`, sweep close-kit
`kettle/sweepkit.py`, queue briefs `kettle/server.py:694-696`).

## Desk-is-files; the app is a viewport

All durable desk state lives under `<project-root>/.kettle/` as ordinary files — no
hidden database. (verified: `desk_dir` → `root/.kettle` `kettle/server.py:634-646`;
no sqlite/dbm/shelve import anywhere in `kettle/`) Any frontend (browser, CLI,
desktop shell, editor plugin) is a **viewport** over the same localhost API and the
same desk files. (verified: one `127.0.0.1` HTTP server `kettle/server.py:3391,3523`;
CLI drives the same `server.py` desk paths `kettle/cli.py:897`)

| Concern | Location |
|--------|----------|
| Charter, memory, review program, archive, outbound egress | `.kettle/` (durable; safe to sync) (verified: `desk_dir` `kettle/server.py:634-646`; `PROJECT.md` charter `kettle/server.py:1651`, `MEMORY.md` + `review-program.md` `kettle/kits/prompts/found.md:3,6`, `archive/` `kettle/sweepkit.py:197`, `outbound/` staging `kettle/sweepkit.py:159-179`) |
| Queue, chatlog, snapshots, session logs, comments | `.kettle/runtime/` (**exclude from file sync**) (verified: `runtime_dir` `kettle/server.py:668-691`; `queue.json` :694-696, `comments.log` :699-700, `session.json` :1041-1046, `snapshots/` :1184-1205, `chatlog.json` :1248-1250; sweep session logs `kettle/sweepkit.py:265-276`) |
| Project registry | `projects.json` (user-local or Application Support for the `.app`) (verified: `kettle/server.py:88-94` user path incl. `Library/Application Support/Kettle/projects.json`, :106-128 resolution order) |
| Preferences / curator provider | `settings.json` (verified: `SETTINGS_PATH` `kettle/server.py:132`; `curator` block + `provider` key :1309-1326) |

**Sync rule:** if the project tree is synced (Dropbox, iCloud, git-annex, etc.), exclude
`.kettle/runtime/` so the sync daemon does not race high-churn rewrites. Durable desk
files may sync normally. (verified: same prescription in `runtime_dir` docstring
`kettle/server.py:669-676`)

Multiple viewports may open one desk. Concurrency is file-level atomic writes, not a
long-lived state daemon. (verified: `atomic_write` = `tempfile.mkstemp` + `os.replace`
`kettle/server.py:1366-1383`, used for queue/session/settings/registry writes)

## Process model

One Python server per machine, binds **`127.0.0.1` only**, default port **4242**.
(verified: `ThreadingHTTPServer(("127.0.0.1", port), …)` `kettle/server.py:3391,3523,3528`;
`DEFAULT_PORT = 4242` :143; single-instance circuit-breaker `prepare_bind`
/`start_server_preferred` :3453-3495) An
identity beacon (`GET /api/ping`) lets a new launch recognize and retire a previous
healthy Kettle instance — never by trusting a stale pidfile alone. Foreign occupants of
the port fall back to an ephemeral port.
(verified: `/api/ping` route `kettle/server.py:2074`, `_ping_kettle` :3397-3408; only a
ping-answering pid is retired :3463-3467,3487 — a healthy *current* predecessor defers
the launch :3468-3469; foreign occupant → `start_server(0)` :3494-3495,3527-3528)

## Viewports

| Viewport | Where |
|----------|--------|
| Browser / server | this repo — `kettle-web` / `kettle --web` |
| Textual TUI | sibling **kettle-tui** — bare `kettle` execs it |
| CLI | this repo — `kettle projects \| queue \| open \| edit \| chat \| …` (built-in TUI editor) |
| macOS `.app` | sibling **kettle-desktop** (loads core web UI + theme packs) |
| VS Code / Cursor | sibling **kettle-vscode** |

Theme packs (marquee **kettle** + bundled + user): [`docs/THEMES.md`](./docs/THEMES.md).

Wire contract: [`API.md`](./API.md).

## Tool tiers

| Tier | Used for | Grant |
|------|----------|--------|
| interview (tool-less) | founding interview (until Finish) | no tools — core survey snapshot only (`survey.py`); Claude: `--tools ""` |
| project-write | review chat, sweep, found/finish | Edit / Write under `acceptEdits`, run with the project as cwd, plus a short shell allowlist with no program-running commands |
| never | anyone | a registered folder's own agent config (hooks, MCP servers: Claude runs with `--setting-sources user --strict-mcp-config`); auto-mutation of append-only records by core |

**Honest fence:** the HTTP file API is fenced (`safe_path`, registered roots).
For curator write tiers, Kettle distinguishes between OS-level containment and tool allowlists:

- When `curator.sandbox.enabled` is set, the turn is wrapped / refused via `kettle.sandbox` (macOS `sandbox-exec` Seatbelt profile). Refusals raise `SandboxRefusalError` — there is no silent fallback to an unfenced run. Roots resolving to `/`, `$HOME`, or a parent of either are refused. The environment drops `SSH_AUTH_SOCK`, `SSH_AGENT_PID`, and `DYLD_*`, and `TMPDIR` points to an isolated per-turn directory under `<root>/.kettle/runtime/tmp/`.
- When unwrapped (`curator.sandbox.enabled: false`, default), write tiers are **trusted, not fenced**: `rm`/`mv`/`cp`/`tee` take arbitrary paths, and Claude's `acceptEdits` auto-approves ordinary filesystem commands. Tool allowlists constrain *which* binaries run, but not *where* they write.

**Measured write-tier status from empirical probe (`tools/fence_probe.py`):**
- **claude**: unwrapped = ESCAPED on basic/../tmp; FENCED on symlink/shell/settings (allowlist refusals). When `curator.sandbox.enabled` is set, the turn is wrapped / refused (reports `unmeasured` until a `--sandbox on` provider run is recorded; `sandbox.MEASURED_UNDER_WRAPPER` is currently empty).
- **chatgpt**: unmeasured.
- **gemini**: unmeasured.
- **grok**: unmeasured.
- **cli**: unmeasured.

Provider quirks for *write* tiers are single-sourced in `runtime.PROVIDER_CAPABILITIES`.
Founding no longer depends on per-provider read-only shell modes.

## Founding state machine

1. **Register** a folder (`kettle add` or in-app add) — **founding sentence
   required** (“what is this, and what do you want from a second reader here?”).
   Seeds an empty desk + queue “awaiting founding.”
2. **Survey** — core maps the folder deterministically (`survey.py`: tree, git
   activity, mtimes). No curator CLI.
3. **Interview** — tool-less **conversation** over that snapshot (one mission
   question in prose; no confirmation card). User’s words beat the files.
4. **Propose** — **Draft Proposal ✓** writes `.kettle/DESK-PROPOSAL.md` into the
   editor. The user edits that file.
5. **Found Desk** — curator digests *user-edited* text and writes the desk
   (charter opens with **Your Words** quoting the founding sentence). A desk is
   **founded** only when `PROJECT.md` exists **and** the queue has a content entry.
6. **Sitting** — user works the queue: read, comment, approve/rework.
7. **Sweep** — closes the sitting: apply rulings, assess diffs, restock queue, stage egress.

## Lineage

Edits are attributed as **agent**, **user**, or **unattributed** — never guessed. Agents
do not relabel user claims. CLI: `kettle lineage` / `kettle bind`. HTTP:
`/api/lineage` and related resolve endpoints. See also the desk’s own ledger files.

## Invariants (non-negotiable)

1. **Localhost only.** File I/O is fenced (resolve-then-`is_relative_to`); registered
   roots extend the fence and registration is gated (under `$HOME`, validated).
2. **Append-only records are never auto-mutated.** Rulings ledgers are applied exactly as
   written; launch-type rulings are logged as directives, never executed by the sweep.
3. **The curator never invents:** briefs are honest; memory records only what is attested
   (by files or by the user’s own words); empty queues say so.
4. **The user’s answers beat the files** where they disagree — and the charter records
   the user’s words, not a paraphrase, where they were exact.
5. **Memory is distillation, not log:** bounded (~80 lines), revisable, evidence-backed;
   the session log holds the particulars.
6. **Every background actor writes a healthbeacon;** silent failure is a bug by
   definition.
7. **No artifact attributes a choice to the user without lineage citation.** Default
   attribution is prototype/agent unless a dated user action says otherwise.

## Security surface (summary)

- No API keys stored — ambient curator-CLI login only.
- File fence on every route that touches the filesystem.
- Per-boot `X-Kettle-Token` (discovery file mode 0600) and Host/Origin gates on
  the localhost HTTP surface. See [`docs/AUTH-TOKEN.md`](./docs/AUTH-TOKEN.md).
- Rendered markdown is allowlist-sanitized (DOMPurify) before HTML (reading view
  and agent chat).
- Admin “fleet” diagnostics are opt-in (`settings.admin.fleet_panels`).
- Remote and multi-user serving are out of scope.

## Layout of this package

Python package under `kettle/` (`server.py`, `cli.py`, `runtime.py`, …), stdlib-only
runtime for server and CLI, with `static/` and `kits/` shipped as package data. Install
**editable** (`pip install -e .`) for contributors, or from a wheel for a self-contained
UI. Install: `uv tool install` / `pipx`, a standalone binary built by
`tools/build-binary.sh`, or an editable checkout (see [`INSTALL.md`](./INSTALL.md)).
`kettle doctor` checks PATH and package-module importability.

**Sitting UI** is only `kettle/static/index.html` (plus themes/fonts). Structure:
[`docs/UI-STRUCTURE.md`](./docs/UI-STRUCTURE.md). Type hierarchy, buttons, and
meta-pane rules: [`docs/UI.md`](./docs/UI.md). Desktop does not fork that file.

## Further reading

| Doc | Role |
|-----|------|
| [`README.md`](./README.md) | Product intro, glossary, quickstart |
| [`docs/REVIEW.md`](./docs/REVIEW.md) | Briefing for a full-tree review of current form |
| [`INSTALL.md`](./INSTALL.md) | Install, PATH, reinstall rule |
| [`API.md`](./API.md) | HTTP contract for viewports |
| [`ROADMAP.md`](./ROADMAP.md) | Phased plan and release ladder |
| [`docs/REPOSITORIES.md`](./docs/REPOSITORIES.md) | Repo ownership, compatibility, cross-repo changes |
| [`docs/RELEASE.md`](./docs/RELEASE.md) | Measurement and gates |
| [`kits/README.md`](./kits/README.md) | Curator playbooks |
