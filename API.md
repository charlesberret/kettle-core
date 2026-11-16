# Kettle HTTP API

Localhost contract for viewports (web UI, desktop sidecar, VS Code/Cursor plugin, future hosts).
(verified: web UI + CLI ship here — kettle/static/, kettle/cli.py; sidecar contract packaging/kettle.spec:70; DRAFT — needs maintainer check: VS Code/Cursor plugin is the external kettle-vscode repo)
Authoritative implementation: `server.py`. Contract tests: `tests/test_server.py`. (verified: kettle/server.py route dispatch :2074+; tests/test_server.py exists)

**Base:** `http://127.0.0.1:<port>/` — default port **4242**. Desktop may use an ephemeral port; see Discovery. (verified: DEFAULT_PORT kettle/server.py:143; ephemeral `--port 0` convention tools/build-binary.sh:64)

**Conventions**

| Rule | Detail |
|------|--------|
| Bind | `127.0.0.1` only (verified: ThreadingHTTPServer(("127.0.0.1", port)) kettle/server.py:3391) |
| Auth | Every `/api/` request requires header `X-Kettle-Token` (per-boot token from `~/.cache/kettle/server.json`) (verified: TOKEN_HEADER :146; RUNTIME_PATH :145; require_token on `/api/` :2010,:2237) |
| Host | `Host` must be `127.0.0.1[:port]` or `localhost[:port]` — else 403 (verified: `_host_allowed` :1944–1952, 403 `bad_host` :1963–1965) |
| Origin | If `Origin` is present, it must be the server's own origin — else 403 (verified: `_origin_allowed` :1953–1959, 403 `bad_origin` :1966–1969) |
| JSON keys | `snake_case` (verified: payload fields — e.g. api_version/desk_schema_version kettle/kettle_contract.py:33–34) |
| Mutations | **POST** only (no PUT/PATCH/DELETE) (verified: no do_PUT/do_PATCH/do_DELETE in kettle/server.py) |
| Errors | `{ "error": "<string>", "code": "<slug>" }` with 400 / 403 / 404 / 500 (`str(e)`, never `repr(e)`) (verified: send_json `{"error","code"}` :1941; KeyError→400 / FileNotFoundError→404 / Exception→500 via str(e) :2228–2233,:2457–2463) |
| Project scope | **`project` is required** on every project-scoped route (query or body). Omitting it returns 400 — it no longer defaults to the first registry entry. (verified: get_project raises KeyError on missing/unknown :601–613 → 400 `bad_request` :2230–2231) |
| File fence | `safe_path()` — registered roots (+ optional `KETTLE_ALLOWED_ROOTS`) (verified: safe_path :799; env roots :406–432) |

---

## Discovery & identity

### `GET /api/ping` (verified: route kettle/server.py:2074)

```json
{
  "app": "kettle",
  "version": "0.2.0",
  "api_version": 0,
  "desk_schema_version": 0,
  "pid": 12345,
  "port": 4242,
  "started": "2026-07-11T14:00:00-0400",
  "projects": "/path/to/projects.json",
  "settings": "/path/to/settings.json",
  "curator": {
    "provider": "claude",
    "command": "claude",
    "command_resolved": "...",
    "command_exists": true,
    "models": {},
    "fence": {
      "status": "unfenced",
      "mechanism": "none",
      "enabled": false
    }
  }
}
```

_(verified: field shape — `"app"` values kettle/server.py:3406; `"version"` = kettle.__version__ kettle/__init__.py:38; `"api_version"`/`"desk_schema_version"` kettle/kettle_contract.py:17–18,33–34; `"curator"` block kettle/runtime.py; `0.2.0`/`4242` are illustrative literals — pyproject.toml:7, server.py:143)_

`version` is the core package version single-sourced from `pyproject.toml`. (verified: importlib.metadata read kettle/__init__.py:38 + pyproject.toml:7)
`api_version` identifies the localhost HTTP/NDJSON contract;
`desk_schema_version` identifies the durable `.kettle/` file format. The
contract versions are integers. (verified: both = 0 — kettle/kettle_contract.py:17–18; scope docstrings :7–8) Version `0` means pre-stable: viewports should
still declare which values they support and report skew clearly instead of
guessing at an unfamiliar route or file shape. A move to `1` is the explicit
compatibility promise. DRAFT — needs maintainer check: the "move to 1" policy is stated intent, not yet code

#### The `curator.fence` object

The `curator.fence` object reports curator process write containment status:

| Field | Type | Description |
|-------|------|-------------|
| `status` | string | `"unfenced"` (sandbox off), `"fenced"` (wrapper on **and** provider is in `sandbox.MEASURED_UNDER_WRAPPER`), `"unmeasured"` (wrapper on, but provider not in `MEASURED_UNDER_WRAPPER` or probe row was UNAVAILABLE), or `"refused(<reason>)"` (sandbox on but cannot be applied; raises `SandboxRefusalError` on spawn). |
| `mechanism` | string | Containment implementation: `"seatbelt"`, `"claude_native"` or `"none"`. |
| `enabled` | boolean | Whether sandbox containment is active in settings (`curator.sandbox.enabled: true`; the only spelling read). |
| `available` | boolean | Whether the containment mechanism is present / executable on this host. |
| `measured` | boolean | Present when enabled: true only for a provider in `sandbox.MEASURED_UNDER_WRAPPER` (currently empty). |
| `gaps` | array of string | Present when seatbelt enabled: optional containment rules not accepted by the host OS (e.g. `file-link`, loopback denies). |

When `curator.sandbox.enabled` is false (or omitted), `status` reports `"unfenced"` and `mechanism` reports `"none"`.
`fenced` requires the provider be in `sandbox.MEASURED_UNDER_WRAPPER` (which is currently empty, so every enabled provider reads `"unmeasured"`).
`capabilities.fenced_writes` follows `status == "fenced"` (so it remains `false` while `"unmeasured"`).
Refusals raise `SandboxRefusalError`: there is no silent fallback to an unfenced run. Roots resolving to `/`, `$HOME`, or a parent of either are refused. The environment is scrubbed (`SSH_AUTH_SOCK`, `SSH_AGENT_PID`, `DYLD_*` stripped), and `TMPDIR` is isolated per-turn under `<root>/.kettle/runtime/tmp/`.

### `POST /api/set-aside` (verified: route kettle/server.py:2276)

"Not this" on one file. Body `{project, id}` sets the entry's status to `set-aside` and stamps
`set_aside` with today's date; `{project, id, undo: true}` returns it to `pending`. Each call is
appended to `.kettle/runtime/set-aside.log`. Returns `{ok, status}`.
(verified: status/`set_aside` stamps + undo + `set-aside.log` append + `{ok, status}` — kettle/server.py:2282–2303)

The proposal entry is refused with 400: it is approved or edited, not dismissed. (verified: refused → 400 `bad_request` kettle/server.py:2284–2286,2296–2298) A set-aside
file always forces a judgment close when the user next finishes a batch, where the agent decides whether the
user meant that file or that kind of file and says so in the round notes. DRAFT — needs maintainer check: the endpoint comment confirms sweep-side handling (kettle/server.py:2277–2278) but the judgment-close mechanism lives in the sweep flow, not verified here

### `GET /api/ui-copy`

The sitting's copy catalog, merged from `static/ui-copy.json` (shipped) and the
user's `sitting-overrides.json`. Every viewport reads this rather than hardcoding
its own wording — see `docs/UI.md` § Shared UI copy.

```json
{
  "_schema": 1,
  "keys": {
    "sweepLabel": {
      "text": "Finish batch",
      "short": "Finish",
      "note": "The button that ends a batch. Internally this is a sweep; the word stays off screen."
    }
  },
  "states": {
    "sweeping": {
      "line": "Finishing the batch…",
      "short": "Applying your decisions and lining up the next batch.",
      "full": "The agent is applying your decisions, reviewing what changed, …",
      "note": "A sweep is running."
    }
  },
  "selectors": {"#addgo": {"text": "go"}},
  "tokens": {"--btn-radius": "5px"},
  "overridden": ["sweepLabel"]
}
```

`text` is the string; `short` is an optional terse variant for a narrow surface
(a TUI status bar) and means the same thing in fewer words; `note` says where the
string appears, so a reader holding only the key can act on it. `overridden` names
the keys the user has changed. `states` holds one message per flow state
(`attached`, `founded`, `sweeping`, `broken`, …) in three registers: `line` for a
status line, `short` for a narrow surface, `full` for an empty pane; states are not
overridable. `selectors` and `tokens` apply to the web sitting
only — a selector relabels one element whose text is still hardcoded, and a token
retunes a CSS custom property.

The same catalog is served as JavaScript at `GET /ui-copy.js`
(`window.KETTLE_UI_COPY`), rendered from the JSON per request so no generated file
can drift from it.

### `POST /api/ui-copy`

Persist an override from the sitting's UI debug mode. Body carries any of `keys`,
`selectors`, `tokens`; a `null` entry (or `""` for one field) removes that
override and restores the shipped value. Returns the merged catalog.

```json
{"keys": {"sweepLabel": {"text": "Close Sitting"}}, "tokens": {"--btn-radius": "2px"}}
```

Writes land in `sitting-overrides.json` beside `settings.json`. Package data under
`static/` is never modified — it is read-only in a wheel and a temporary
extraction inside the standalone binary.

Refused with 400: a key that is not an identifier, a selector broader than a
single `#id`, a field outside `text`/`short`/`title`/`placeholder`/`aria-label`,
a token name that is not a CSS custom property, a token value containing
`;` `{` `}` `url(` or `var(`, text over 2000 characters, or more than 500
overrides in total.

### `GET /api/ui-copy/promote`

What it would take to fold the current overrides back into the shipped catalog:
`ready` (key overrides, a one-line edit to `ui-copy.json`), `needs_key` (selector
overrides whose string is still hardcoded in `index.html`, so promoting means
minting a key and tagging the element), and `tokens` (defaults that would move on
`:root`). Returned as data for an agent to carry out.

### `GET /api/themes`

Color theme catalog for the sitting Appearance menu, desktop shell, and CLI
parity. Packs are host-neutral JSON under `static/themes/` plus the user themes
directory (see `docs/THEMES.md`).

```json
{
  "default": "kettle",
  "user_dir": "/Users/you/Library/Application Support/Kettle/themes",
  "themes": [
    { "id": "kettle", "label": "Kettle", "marquee": true, "source": "bundled" },
    { "id": "nord", "label": "Nord", "marquee": false, "source": "bundled" }
  ]
}
```

Query `full=1` includes a `packs` object mapping each id to the web-shaped
preset (`dark` / `light` with `--ansi-N` colors and role maps).

### `GET /api/themes/<id>`

One pack in web-shaped form (`label`, `dark`, `light`, `marquee`, `source`).
Invalid ids return 400; missing packs return 404.

### `POST /api/themes/install`

Install a host-neutral theme pack into the user themes directory (same path the
CLI reads). Body is the pack object (`schema_version`, `id`, `label`, `dark`,
`light`, …).

```json
{ "ok": true, "id": "my-theme", "label": "My Theme", "path": "…/themes/my-theme.json", "pack": { "…": "web-shaped" }, "catalog": { "…": "metadata" } }
```

Validation errors return 400.

### `GET /api/curator/catalog`

Single source of truth for desk/settings model UIs:

```json
{
  "providers": [{ "id": "claude", "label": "Claude Code", "command": "claude", "command_exists": true, "hint": "…", "stream": "stream-json" }],
  "models": [{ "id": "sonnet", "provider": "claude", "label": "Sonnet", "blurb": "…", "good_for": ["setup","chat"], "effort_supported": true }],
  "models_by_provider": { "claude": ["fable", "haiku", "opus", "sonnet"] },
  "efforts_by_provider": { "claude": [{ "id": "high", "label": "high" }] },
  "defaults_by_provider": { "claude": { "setup": "sonnet", "chat": "sonnet" } },
  "menu": { "claude": ["haiku", "sonnet", "opus"] },
  "visible": [{ "id": "sonnet", "provider": "claude", "ready": true, "forced": false }],
  "active": { "provider": "claude", "command": "claude", "models": {}, "effort": "default" }
}
```

- `menu` = user checkmarks (`settings.curator.menu`); seeded to Claude sonnet/opus/haiku when missing.
- `models_by_provider` / `visible` model order = A–Z by display label within each provider.
- `visible` = checked ∩ CLI-on-PATH only (`forced` remains on the wire as always `false`; the active chat model is no longer force-included).

### `POST /api/curator`

Atomic curator selection: write provider + model (+ optional effort/command/per-task
models) in one settings merge, instead of a partial `PATCH /api/settings`. This is what
the desk model menu calls.

```json
{ "provider": "claude", "model": "sonnet", "task": "chat", "effort": "high" }
```

`task` defaults to `"chat"` when omitted; `model` may also be paired with `models`
(`{ "chat": "sonnet", "setup": "opus" }`) or a custom `command` for a non-default CLI.
Invalid provider/model combinations return 400.

```json
{ "ok": true, "settings": { "…": "full settings dict" }, "active": { "provider": "claude", "command": "claude", "models": {}, "effort": "default", "…": "same shape as GET /api/curator/catalog `active`" } }
```

### `GET /api/git/activity?project=<id>&weeks=auto`

Local activity heatmap for the project root (desk chrome strip next to the
project selector). Implementation: [`gitmap.py`](./kettle/gitmap.py).

| Pin | Choice |
|-----|--------|
| Root | Registered project `root` only (no parent walk-up) |
| Source | **`git`** when the root is a work tree (commit heatmap); else **`mtime`** (files by last-modified day — Seafile / notes / System trees) |
| Window | **Adaptive** by default (history age → 2–26 weeks). Pass `weeks=N` to force fixed. |
| Grain | `day` when dense; `week` (one bar per week) when sparse / young |
| Week start | **Sunday** (GitHub classic) for day grain |
| Git scope | `git log --all`, all authors |
| mtime walk | Skips `.kettle` / `.git` / `node_modules` / venvs / build noise; caps at 12k files |
| Levels | 0–7 in **sevenths** of full (1 commit or 1 file-touch / 1 active day = 1/7); quieter of absolute × relative |
| Network | None |

```json
{
  "ok": true,
  "git": true,
  "source": "git",
  "weeks": 8,
  "grain": "week",
  "rows": 1,
  "adaptive": true,
  "dow_start": 0,
  "first_date": "2026-06-01",
  "last_date": "2026-07-28",
  "repo_first": "2026-06-03",
  "total": 12,
  "max": 4,
  "cells": [
    { "date": "2026-06-01", "date_end": "2026-06-07", "count": 2, "level": 2 }
  ]
}
```

Non-git example (`source: "mtime"`): `count` is files whose mtime falls on that day/week;
UI paints the strip with the link (blue) wash instead of good (green).

- Omit `weeks` / `weeks=auto` → adaptive. `weeks=4` → fixed 4-week window.
- Day grain: `rows=7`, cells column-major (week × weekday). Week grain: `rows=1`, one cell per week.
- Restart the server after updating `kettle/gitmap.py` or any other module under the
  `kettle/` package (an editable install picks up `.py` changes on restart, not live).

- Set on **every** bind path (`start_server` and `main` / sidecar) via `_record_bind`.
- Discovery cache: `~/.cache/kettle/server.json` (mode **0600**) — `{ pid, port, started, url, projects, settings, token }`.
  Viewports and CLI read `token` and send it as `X-Kettle-Token` on every `/api/` call. Ping remains the identity authority.
- The reference web UI receives the token via a served `<meta name="kettle-token">` injection (same-origin; zero user-visible change).
- Circuit-breaker: a second launch on 4242 defers unless the predecessor is stale or `--replace` is passed.

### Registry paths (which desk am I talking to?)

Resolution order (`resolve_projects_path`):

1. `$DESK_PROJECTS` — explicit (desktop sidecar always sets this)
2. Kettle user registry if it exists — macOS `~/Library/Application Support/Kettle/projects.json`, else `~/.config/kettle/projects.json`
3. Existing legacy Setsweep user registry, used in place without splitting state
4. Repo-local `<kettle-core>/projects.json` if present (development checkout)
5. Otherwise the Kettle user path (first write creates the shared registry)

Desktop always points `DESK_PROJECTS` at Application Support. After the `.app` has run once, CLI `kettle` without an override prefers that same file when present — one desk across viewports.

`GET /api/ping` and `GET /api/projects` expose the live path (`projects` / `registry`).

### Port discovery (multi-viewport)

| Viewport | Port behavior |
|----------|---------------|
| CLI `kettle-web` / `kettle --web` | Prefers **4242** (circuit-breaker / `--replace`) |
| Desktop `.app` | Prefers **4242** when free; otherwise ephemeral |
| VS Code / Cursor | Tries `kettle.serverUrl` → `server.json` → `:4242`, each validated by ping |

When desktop falls back to an ephemeral port, the plugin finds it via `server.json` (last successful bind). Prefer one live core when possible — two desks (repo registry vs Application Support) can diverge.

### Side-effecting GETs

`GET /api/queue` and `GET /api/interview` heal founding status and (queue) create snapshots by default. Pass **`?mutate=0`** for a pure read (plugin polling).

### Founding state machine

Call order and derived state per flow: [`docs/SITTING-FLOWS.md`](./docs/SITTING-FLOWS.md).

| `status` | Meaning |
|----------|---------|
| `none` | No session / not started |
| `interviewing` | Founding interview in progress (tool-less chat over core survey) |
| `proposing` | `DESK-PROPOSAL.md` drafted; user edits/approves |
| `founded` | `PROJECT.md` (the charter) exists **and** the queue holds ≥1 *content* entry (the proposal alone does not count) |

`GET /api/interview` also returns:

- `founded` — the founded predicate above, as a boolean. **Viewports use this.**
- `has_charter` — `PROJECT.md` exists
- `has_session` — project session id present
- `has_entries` / `entry_count` — **content** queue items only (**available under `mutate=0`**).
  Entries alone do not mean founded: a found run can file entries and fail to write the charter.
- `has_proposal` / `proposal_path` — desk proposal on disk or queued

A sole `desk-proposal` entry keeps status `proposing`. While proposing, only a founding step
(`POST /api/found`, `POST /api/bootstrap`, `kettle found`) may promote the desk to `founded` —
a propose turn or a queue read never does. When `DESK-PROPOSAL.md` exists on an unfounded desk
but its queue entry is missing (a failed Found Desk, or a propose turn that wrote no entry), the
mutating `GET /api/interview` re-files it.

Flow: `POST /api/interview` → `POST /api/propose` (finish) → user edits → `POST /api/approve`
on the proposal (`founding: true`) → `POST /api/found` (digest proposal + first batch) → check
`GET /api/interview` `founded` before announcing success. `/api/interview` starts a fresh
session (with the founding role, survey and sentence) unless the stored session is already an
interview.

Idempotency: `POST /api/interview`, `/api/propose`, `/api/found`, and `/api/bootstrap` short-circuit
with an NDJSON notice when the desk is already `founded`, or when `/api/found`/`/api/bootstrap` can
heal from existing content entries. Use `POST /api/projects/refound` to start over.

### Diff responses

| Route | Canonical key | Legacy alias |
|-------|---------------|--------------|
| `GET /api/diff` | `text` (string) | `diff` (same string) |
| `GET /api/diffstat` | `stat` (`{added,removed}\|null`) | `diff` (same object) |

Prefer `text` / `stat` in new clients. Unknown `id` values return **404**
`{ "error": "unknown entry id: …", "code": "not_found" }` (not an empty success).

---

## Auth & request guards

Every route under `/api/` requires:

```
X-Kettle-Token: <token from ~/.cache/kettle/server.json>
```

Missing or wrong token → **403** `{ "error": "…", "code": "auth" }` with a short hint.
Static assets (`/`, `/index.html`, scripts, fonts) do not require the token.

Defense in depth on **all** requests (including static):

| Check | Reject when | Code |
|-------|-------------|------|
| `Host` | not `127.0.0.1[:port]` / `localhost[:port]` | `bad_host` |
| `Origin` | header present and not `http://127.0.0.1:<port>` / `http://localhost:<port>` | `bad_origin` |

Absent `Origin` (curl, native clients) is allowed.

### Error envelope

Handler failures use `{ "error": "<str(e)>", "code": "<slug>" }`:

| Situation | Status | `code` |
|-----------|--------|--------|
| Malformed JSON body | 400 | `bad_json` |
| Missing / unknown project or field | 400 | `bad_request` |
| Auth / Host / Origin | 403 | `auth` / `bad_host` / `bad_origin` |
| Missing file (incl. POST `/api/save`) | 404 | `not_found` |
| Curator CLI missing or not executable (streaming routes, before the stream starts) | 500 | `curator_unavailable` |
| `queue.json` exists but is not valid JSON (never overwritten) | 409 | `queue_corrupt` |
| A desk write would follow a symlink out of the project | 403 | `unsafe_path` |
| `POST /api/projects/refound` while a curator turn is streaming on that desk | 409 | `busy` |
| Unhandled exception | 500 | `internal` |

Never `repr(e)` in response bodies.

---

## Response modes

### JSON

Most routes return `application/json`.

Success shapes vary today (see Stability notes). Prefer:

- Mutations: `{ "ok": true, ... }`
- Resources: bare object or `{ "projects": [...] }` as documented per route

### NDJSON streams

`Content-Type: application/x-ndjson` — **not** a single JSON object. Clients must read line-by-line.

| Event `t` | Fields | Meaning |
|-----------|--------|---------|
| `model` | `s`, `session?` | Model / session id |
| `text` | `s` | Assistant text chunk |
| `tool` | `s`, `tool?`, `path?` | Tool use hint |
| `activity` | `s`, `kind?` | Coarse working-state hint for chrome (for example `thinking…`); never provider reasoning text |
| `usage` | `context`, `peak`, `window`, … | Live context meter |
| `done` | `cost?`, `ctx?`, `usage?`, `error?` | Turn finished |
| `error` | `s` | Process / parse failure |

**Streaming routes:** `POST /api/chat`, `/api/compact`, `/api/sweep`, `/api/refresh-briefs`, `/api/bootstrap`, `/api/interview`, `/api/propose`, `/api/found`.

Every established NDJSON stream ends with exactly one terminal `done` event. Failures
emit `error` immediately before `done`; no event follows `done`. If the curator process
cannot be spawned, the route fails before streaming with one JSON 500 response instead.
The server kills a curator that emits no normalized event for
`settings.curator.idle_timeout_s` seconds (default 300) and closes it as
`error` → `done`. A client disconnect also kills the curator process.

---

## Tool tiers

Every agentic turn — HTTP route or CLI — runs under one abstract **tool tier**, single-sourced
in `runtime.TOOL_TIERS` and mapped to each provider's CLI dialect by `runtime.tools_argv`.
There is no second copy in `server.py`; `build_turn_cmd` (→ `runtime.build_argv`) is the only
path that arms a turn.

| Tier | Used by | Write? | Powers (abstract) |
|------|---------|--------|-------------------|
| `interview` | founding interview (`/api/interview`) | no | **none** (tool-less; core survey snapshot) |
| `chat` | HTTP review chat + compact (`/api/chat`, `/api/compact`) | yes (`acceptEdits`) | Read/Glob/Grep/Edit/Write + narrow shell (`ls`/`cat`/`head`/`tail`/`wc`) |
| `agent` | CLI review chat (`kettle chat`) | yes (`acceptEdits`) | Read/Glob/Grep/Edit/Write + everyday shell kit (adds `echo`/`grep`/`uniq`/`diff`/`date`/`basename`/`dirname`/`mkdir`/`mv`/`cp`) |
| `sweep` | founding/found, propose, refresh-briefs, sweep, bootstrap (`/api/found`, `/api/propose`, `/api/refresh-briefs`, `/api/sweep`, `/api/bootstrap`, `kettle found`, `kettle refresh-briefs`) | yes (`acceptEdits`) | Edit/Write + `mkdir`/`mv`/`cp`/`rm`/`tee` |

The HTTP `/api/chat` route and the CLI `kettle chat` are two different tiers today
(`chat` vs `agent`) — same write posture (`acceptEdits`, project cwd), different shell
allowlist. Single-sourced in `runtime.TOOL_TIERS`; each caller's `tools_tier=` argument
to `build_turn_cmd` is the ground truth if this table and the code ever disagree.

### What a tier is — and is not

A tier is an **allowlist of tool names**. It constrains *which* binaries a turn may run. It
does **not** constrain *where* those binaries write: `Edit`/`Write` and the allowed `mv`,
`cp`, `rm`, `tee` (`sweep`) or `mv`, `cp` (`agent`) all take arbitrary paths. So every
write-bearing tier is **trusted, not fenced** — the project-root boundary is a convention
the prompts ask agents to respect, not a boundary the system enforces. `sed`, `awk`,
`rg --pre`, `fd -x`, and `find -exec` are deliberately **excluded** from every shell
allowlist (`runtime.SHELL_KIT`/`SHELL_CHAT`/`SHELL_SWEEP`) because each can be used to run
an arbitrary program, which would turn a Bash prefix allowlist into open execution
(verified 2026-09-15: `rg --pre ./x.sh` ran under the `chat` tier with no denial). Search
and listing go through the built-in Grep/Glob tools; text changes go through Edit.

On the `claude` provider, every write-bearing tier (and the interview tier) additionally
appends `--setting-sources user --strict-mcp-config` (`runtime.CLAUDE_PROJECT_ISOLATION`)
so a registered folder's own `.claude/settings*.json` hooks and `.mcp.json` servers cannot
run on a Kettle turn; the interview tier further passes `--tools ""` to strip Claude's
built-in tool surface, since `--permission-mode plan` alone still leaves ~34 built-ins and
any connected MCP tools active. These isolation flags are Claude-specific — the generic
`cli` provider dialect does not add them.

Kettle provides two distinct security surfaces:
1. **HTTP file routes** (`/api/file`, `/api/save`): hard-fenced by `safe_path()` to registered roots (+ optional `KETTLE_ALLOWED_ROOTS`).
2. **Curator process write tiers**:
   - When `curator.sandbox.enabled` is set, the turn is wrapped / refused via `kettle.sandbox` (macOS `sandbox-exec` Seatbelt profile). Refusals raise `SandboxRefusalError` — there is no silent fallback to an unfenced run. Roots resolving to `/`, `$HOME`, or a parent of either are refused. The environment drops `SSH_AUTH_SOCK`, `SSH_AGENT_PID`, and `DYLD_*`, and `TMPDIR` points to an isolated per-turn directory under `<root>/.kettle/runtime/tmp/`.
   - When unwrapped (`curator.sandbox.enabled: false`, default), write tiers are **trusted, not fenced**: `rm`/`mv`/`cp`/`tee` accept arbitrary target paths, and Claude's `acceptEdits` auto-approves ordinary filesystem commands.

### Per-provider capability matrix

A tier is only as real as the provider's CLI makes it. These booleans (source:
`runtime.PROVIDER_CAPABILITIES`, surfaced on `/api/ping` `curator.capabilities` and
`/api/curator/catalog` `active.capabilities` + each `providers[]` entry) state what each
provider guarantees under the argv `runtime.tools_argv` builds, calibrated against empirical
probe measurements (`tools/fence_probe.py`):

| Provider | `read_only_tier` (interview) | `tool_allowlist` | `resume` | `effort` | `fenced_writes` (write tiers) | Containment Mechanism |
|----------|:---:|:---:|:---:|:---:|:---:|:---|
| claude   | ✅ tool-less (`--permission-mode plan`) | ✅ | ✅ | ✅ | unwrapped = ESCAPED on basic/../tmp; FENCED on symlink/shell/settings (allowlist refusals); when `curator.sandbox.enabled` is set, the turn is wrapped / refused (reports `unmeasured` until a `--sandbox on` provider run is recorded; `MEASURED_UNDER_WRAPPER` is currently empty) | `macos-seatbelt` when `curator.sandbox.enabled` is set; otherwise none (unwrapped) |
| cli      | ✅ tool-less (`--permission-mode plan`) | ✅ | ✅ | ✅ | unmeasured | unmeasured |
| chatgpt (codex) | ✅ (`--sandbox read-only`) | ❌ (sandbox, not allowlist) | ✅ | ✅ | unmeasured | unmeasured |
| gemini   | ✅ (`--approval-mode plan`) | ❌ | ✅ | ❌ (no effort flag) | unmeasured | unmeasured |
| grok     | ✅ tool-less (`--permission-mode plan`, no Bash) | ❌ | ✅ | ✅ | unmeasured | unmeasured |

Only no-model seatbelt probe rows are measured FENCED so far (`probe/TABLE-sbon.md`). Because `MEASURED_UNDER_WRAPPER` is currently empty, every enabled provider reports `unmeasured` on `/api/ping`, and `capabilities.fenced_writes` evaluates to `false`.

**Founding interview (`/api/interview`)** is the trust ceremony and is **tool-less for every
provider**: core runs a deterministic survey (`survey.py` → `.kettle/runtime/survey.json`)
and injects it into the first turn. The curator rephrases that snapshot into a short
conversation (one mission question in prose — no confirmation card, no shell, no writes).
Users never see provider capability essays for founding. Register requires a founding
sentence; a desk is founded only with `PROJECT.md` **and** a content queue entry.

**Legacy / optional enforcement.** `read_only_unavailable` (HTTP 409) remains for callers that
request a shell-bearing read-only posture from a provider that cannot guarantee it, unless
`curator.allow_unfenced_readonly: true` (stream opens with a `[read-only downgrade]` notice).
`/api/interview` does not use that path.

---

## Route tiers

### Tier 0 — lifecycle

| Method | Path | Notes |
|--------|------|-------|
| GET | `/api/ping` | Identity beacon |

### Tier 1 — plugin MVP

| Method | Path | `project` | Notes |
|--------|------|-----------|-------|
| GET | `/api/projects` | — | `{ projects, home, registry }` |
| GET | `/api/queue` | required | Side effects: snapshots, founded healing |
| POST | `/api/approve` | required | Bookmark only — not the commit |
| POST | `/api/comment` | required | |
| POST | `/api/sweep` | required | **NDJSON** — mechanical close-kit first when quiet; accrue-only or full judgment prompt otherwise |
| POST | `/api/refresh-briefs` | required | **NDJSON** — rewrite `brief` + `ask` on the current queue only (cold re-entry standard; no archive/restock) |

### Tier 2 — full sitting

| Method | Path | Mode |
|--------|------|------|
| GET | `/api/file` | JSON — `path` + `project` required |
| POST | `/api/save` | JSON — `path`/`content` required; `project` optional (lineage only) |
| GET/POST | `/api/chatlog` | JSON |
| POST | `/api/chat` | **NDJSON** |
| POST | `/api/compact` | **NDJSON** |
| POST | `/api/clear-session` | JSON |
| GET/POST | `/api/settings` | JSON — POST deep-merges `curator` / `agents` / `curator.menu` / `egress` / `admin` |
| GET | `/api/curator/catalog` | Canonical model catalog, menu checkmarks, provider readiness, `visible` desk list |
| POST | `/api/curator` | JSON — atomic provider + model (+ effort) write; see above |

`POST /api/refresh-briefs` is documented once, in Tier 1 above — it does not require the
full sitting.

Settings groups added for public installs (brief 10):

- `egress.routes` — map of egress kind → route hint string. Product defaults are
  neutral (`peers`, `escalation`, `launch`, `domain`, `approval` → `peers`). Personal
  fleet names belong here, not in code.
- `admin.fleet_panels` — boolean, default false. When true, `/api/admin` includes
  sentinel / desk-events / watcher beacon. Optional persona-family scan runs only when
  `admin.persona_family_relpath` is also set (relative path under a project root).

### Tier 3 — founding

| Method | Path | Mode |
|--------|------|------|
| GET | `/api/interview` | JSON status |
| POST | `/api/interview` | **NDJSON** (read-only chat phase) |
| POST | `/api/propose` | **NDJSON** (finish → write `DESK-PROPOSAL.md` + queue entry) |
| POST | `/api/found` | **NDJSON** (after proposal approve: digest + content batch) |
| POST | `/api/bootstrap` | **NDJSON** (legacy one-shot; CLI / API) |
| POST | `/api/projects/add` | JSON |

### Tier 4 — desk admin

| Method | Path | `project` | Mode | Notes |
|--------|------|-----------|------|-------|
| GET | `/api/kits` | — | JSON | Catalog of shipped defaults and user custom kits `{ kits, kinds }` (verified: kettle/server.py:2095) |
| POST | `/api/kits/save` | — | JSON | Save or fork custom kit override `{ key, kit }` (verified: kettle/server.py:2431) |
| POST | `/api/kits/delete` | — | JSON | Delete custom kit override `{ key }` (verified: kettle/server.py:2433) |
| GET | `/api/admin` | optional | JSON | Read-only debug snapshot for admin overlay (`?project=<id>`) (verified: kettle/server.py:2129) |
| GET | `/api/lineage` | required | JSON | File edit attribution status `{ baseline_ts, counts, changed, changes }` (verified: kettle/server.py:2131) |
| POST | `/api/lineage/resolve` | required | JSON | Resolve unattributed file `{ project, path, as }` (verified: kettle/server.py:2400) |
| POST | `/api/lineage/accept` | required | JSON | Re-baseline current tree as seen `{ project }` (verified: kettle/server.py:2406) |
| POST | `/api/lineage/bind` | required | JSON | Add/refresh `kettle:lineage` directive in `CLAUDE.md` `{ project }` (verified: kettle/server.py:2412) |
| POST | `/api/projects/edit` | in body (`id`) | JSON | Update project name, root, kit, max_depth `{ id, name, root, ... }` (verified: kettle/server.py:2427) |
| POST | `/api/projects/delete` | in body (`id`) | JSON | Unregister project from `projects.json` `{ id }` (preserves disk files) (verified: kettle/server.py:2425) |
| POST | `/api/projects/refound` | in body (`id`) | JSON | Reset desk state to restart founding interview `{ id }` (verified: kettle/server.py:2429) |
| POST | `/api/entry` | required | JSON | Whitelist field updates on queue entry `{ project, id, fields }` (verified: kettle/server.py:2443) |
| GET | `/api/diff` | required | JSON | Unified diff for entry (`?project=<id>&id=<entry>`) (verified: kettle/server.py:2146) |
| GET | `/api/diffstat` | required | JSON | Diffstat for entry (`?project=<id>&id=<entry>`) (verified: kettle/server.py:2157) |

**Diff caveat:** `/api/diff` returns `{ "diff": "<unified text>" }`; `/api/diffstat` returns `{ "diff": { "added", "removed" } | null }` — same key, different types. Prefer `text` and `stat` in new clients (see Diff responses).

#### `GET /api/kits` (verified: route kettle/server.py:2095)

Lists all effective curator kits (each kind's shipped default or user override, plus any custom user kits) and available kinds.

```json
{
  "kits": [
    { "_key": "writing", "_source": "default", "prompt": "...", "tools": [] }
  ],
  "kinds": ["writing", "code", "records", "knowledge", "inbox"]
}
```
_(verified: route dispatch kettle/server.py:2095–2097; `list_kits` and `KINDS` kettle/kits.py:16,224–240)_

#### `POST /api/kits/save` (verified: route kettle/server.py:2431)

Saves a user kit override or custom kit into settings (`settings.kits[key]`). Shipped kit files on disk remain pristine.

Body:
- `key` (string, required): kit identifier (shipped kind name or custom kit name)
- `kit` (object, required): kit definition object

Returns `{ "kits": [...], "kinds": [...] }` with the refreshed kit catalog. Refuses with 400 `{"error": "key and kit object required"}` if `key` is empty or `kit` is not an object.
_(verified: route dispatch kettle/server.py:2431–2432; handler `save_kit` kettle/server.py:2878–2889)_

#### `POST /api/kits/delete` (verified: route kettle/server.py:2433)

Deletes a user kit override or custom kit from settings (`settings.kits`). If a shipped default exists for that kind, deleting the override restores the shipped default.

Body:
- `key` (string, required): kit identifier to remove

Returns `{ "kits": [...], "kinds": [...] }` with the refreshed kit catalog.
_(verified: route dispatch kettle/server.py:2433–2434; handler `delete_kit` kettle/server.py:2890–2897)_

#### `GET /api/admin` (verified: route kettle/server.py:2129)

Read-only debug snapshot for the admin overlay. Missing files surface as `null`, never a 500 error.

Query:
- `project` (string, optional): active project ID to mark in `server.active`

```json
{
  "server": {
    "port": 4242,
    "claude_path": "...",
    "claude_exists": true,
    "curator_path": "...",
    "curator_exists": true,
    "curator": { "provider": "claude", "command": "claude", "command_resolved": "...", "command_exists": true, "models": {} },
    "project_count": 1,
    "active": "my-project"
  },
  "settings": {},
  "projects": [
    {
      "id": "my-project",
      "name": "My Project",
      "root": "/path/to/project",
      "entries": 5,
      "status": { "pending": 4, "approved": 1 },
      "comments": 0,
      "snapshots": 2,
      "chatlog": true,
      "sessions": true,
      "error": null,
      "persona_family": null
    }
  ],
  "fleet_panels": false,
  "sentinel": null,
  "events": null,
  "watcher": null,
  "watch_health": null
}
```
_(verified: route dispatch kettle/server.py:2129–2130; `admin_report` and `_project_debug` kettle/server.py:1831–1920)_

#### `GET /api/lineage` (verified: route kettle/server.py:2131)

Attribution status for a desk: returns reconciled change counts and the list of file changes since the baseline, attributed to `agent`, `user`, or `unattributed`.

Query:
- `project` (string, required): project identifier (400 `bad_request` if missing or unknown)

```json
{
  "baseline_ts": "2026-11-13T12:00:00Z",
  "counts": { "agent": 1, "user": 0, "unattributed": 2 },
  "changed": 3,
  "changes": [
    { "path": "notes.md", "status": "unattributed" }
  ]
}
```
_(verified: route dispatch kettle/server.py:2131–2133; `lineage.status` kettle/lineage.py:248–257)_

#### `POST /api/lineage/resolve` (verified: route kettle/server.py:2400)

Records user attribution for an unattributed file change by appending an edit claim to `.kettle/working-record.jsonl`. When `settings.lineage_git` is true, also records a git snapshot.

Body:
- `project` (string, required): project identifier
- `path` (string, required): desk-relative file path to resolve
- `as` (string, optional, default `"user"`): actor kind (`"user"` or `"agent"`)

Returns `{ "ok": true }`.
_(verified: route dispatch kettle/server.py:2400–2405; `lineage.resolve` kettle/lineage.py:309–318)_

#### `POST /api/lineage/accept` (verified: route kettle/server.py:2406)

Accepts current tree state as the reconciled baseline, writing `.kettle/baseline.json`. When `settings.lineage_git` is true, also commits a git snapshot.

Body:
- `project` (string, required): project identifier

```json
{ "ok": true, "ts": "2026-11-13T13:00:00Z", "files": 42 }
```
_(verified: route dispatch kettle/server.py:2406–2411; `lineage.accept_baseline` kettle/lineage.py:157–164)_

#### `POST /api/lineage/bind` (verified: route kettle/server.py:2412)

Adds or refreshes the fenced `<!-- kettle:lineage -->` directive in the project's `CLAUDE.md`, and creates `.kettle/EDITING.md` if absent. Idempotent.

Body:
- `project` (string, required): project identifier

```json
{
  "ok": true,
  "file": "/path/to/project/CLAUDE.md",
  "action": "appended",
  "editing_created": true
}
```
`action` is `"created"`, `"updated"`, or `"appended"`.
_(verified: route dispatch kettle/server.py:2412–2414; `lineage.ensure_directive` kettle/lineage.py:353–394)_

#### `POST /api/projects/edit` (verified: route kettle/server.py:2427)

Edits an existing project's metadata in the registry (`projects.json`). The project `id` stays fixed.

Body:
- `id` (string, required): project identifier
- `name` (string, required): project display name
- `root` (string, required): directory path on disk (must exist and resolve to an accessible folder)
- `kit` (string, optional): kit key assignment (empty string unassigns)
- `max_depth` (integer, optional): traversal depth limit (≥1; 0 or omitted unbounds)

Returns `{ "projects": load_projects(), "home": str(HOME) }`. Returns 400 on empty name/root, invalid directory, root conflict, or unknown project ID.
_(verified: route dispatch kettle/server.py:2427–2428; handler `edit_project` kettle/server.py:2913–2962)_

#### `POST /api/projects/delete` (verified: route kettle/server.py:2425)

Unregisters a project from the registry (`projects.json`). The project's files on disk and its `.kettle/` desk directory are intentionally left untouched.

Body:
- `id` (string, required): project identifier to unregister

Returns `{ "projects": load_projects(), "home": str(HOME) }`. Returns 400 `{"error": "no such project: <id>"}` if the project is not in the registry.
_(verified: route dispatch kettle/server.py:2425–2426; handler `delete_project` kettle/server.py:2899–2911)_

#### `POST /api/entry` (verified: route kettle/server.py:2443)

Updates fields on a queue entry in `queue.json`. Edits are strictly filtered against the `ENTRY_FIELDS` whitelist: `{"title", "status", "urgency", "ask_type", "ask", "unblocks", "brief", "source"}`. Any field passed with `null` or `""` is deleted from the entry. Core fields (`id`, `path`, `session`) cannot be modified through this route.

Body:
- `project` (string, required): project identifier
- `id` (string, required): queue entry identifier
- `fields` (object, required): dictionary of allowed fields to update or clear

```json
{
  "project": "my-project",
  "id": "refounding-merge",
  "fields": { "status": "approved", "urgency": "high" }
}
```

Returns:
```json
{
  "ok": true,
  "entry": { "id": "refounding-merge", "path": "...", "status": "approved", "urgency": "high" }
}
```
Returns 400 if `project` or `id` is missing/unknown, or 409 `queue_corrupt` if `queue.json` is corrupt.
_(verified: route dispatch kettle/server.py:2443–2444; handler `update_entry` and `ENTRY_FIELDS` kettle/server.py:2466–2483)_

### Tier 5 — host-specific / experimental

| Path | Notes |
|------|-------|
| `/api/open-link` | macOS `open -t`; 404 uses `{ "error": "…", "code": "not_found" }` (no `ok: false`) |

---

## Stability notes (consistency backlog)

1. Success envelopes still vary (`{ok}` vs bare resource). `POST /api/projects/add` returns `{ ok, project, home, …flat fields }`.
2. Legacy `diff` key on both `/api/diff` and `/api/diffstat` remains for back-compat; new clients should use `text` / `stat`.
3. Errors are `{ "error": string, "code": string }` on handler failure paths (`str(e)`, never `repr(e)`). Some older hand-written 4xx responses may still omit `code`.
4. Two cores with different registries remain possible if `$DESK_PROJECTS` differs — check `ping.projects` before assuming a shared desk.
