# Security policy

## Supported versions

Kettle is pre-1.0. (verified: pyproject.toml:7 `version = "0.2.0"`) Security fixes are applied to the latest release and the
current `main` branch. DRAFT — needs maintainer check: `main` exists (`git branch` → main; origin/HEAD → origin/main) but no release tags in the repo and the fix-application policy cannot be verified in-tree.

## Reporting a vulnerability

Please do not open a public issue for a suspected vulnerability. Use GitHub's
private vulnerability reporting for
[charlesberret/kettle-core](https://github.com/charlesberret/kettle-core/security/advisories/new). (verified: repo slug — `git remote -v` → github.com:charlesberret/kettle-core.git) DRAFT — needs maintainer check: private vulnerability reporting is enabled on the repo (not verifiable from the tree).
If that surface is unavailable, contact the maintainer through the address in
the Git commit metadata. (verified: commit metadata carries an address — `git log -1 --format=%ae`) DRAFT — needs maintainer check: that address is a GitHub `@users.noreply.github.com` noreply, which will not reach the maintainer by email.

Include:

- the affected version or commit;
- the smallest reproducible case;
- the expected and observed security boundary;
- any evidence of data access, command execution, or network exposure.

You should receive an acknowledgement within seven days. A fix and disclosure
timeline will be coordinated after the report is reproduced. DRAFT — needs maintainer check: acknowledgement-window and coordination commitments are policy; nothing in-tree verifies them.

## Security boundaries

Kettle is a single-user, local-first review application. Its security model is built on clear divisions of responsibility and verified local boundaries:

1. **Loopback server bind.** The backend server binds strictly to `127.0.0.1`. Remote or multi-user network hosting is unsupported and out of scope. HTTP routes are protected by per-boot tokens (`X-Kettle-Token`) and Host/Origin validation.

2. **HTTP file API fence.** All file operations handled by Kettle's own HTTP routes (`/api/file`, `/api/save`, diffs, lineage) are strictly fenced to registered project roots and `$HOME` by `safe_path()`. Path traversal (`..`), null bytes, and symlinks traversing outside the project root are rejected with 403 `unsafe_path`.

3. **Curator process containment (writes contained, processes can escape).** When sandbox containment is active (`curator.sandbox.enabled: true`), curator CLI processes are held within an OS-level sandbox (such as macOS `sandbox-exec` profiles). This is a **containment boundary, not hermetic isolation** ("writes contained, processes can escape"):
   - **Allowed paths**: The registered project root, `.kettle/`, process temporary directories, and the CLI's required session/cache paths.
   - **Denied paths**: Writes outside the project root (including `$HOME`, `/tmp`, and other project trees) are denied by the kernel. User-level configuration and hook files (such as `~/.claude/settings*.json` or global hook scripts) are denied to prevent persistent privilege escalation across turns. Reading Kettle's discovery file (`~/.cache/kettle/server.json`, which holds the per-boot API token) is denied.
   - **Refusals raise SandboxRefusalError**: When containment is requested, any configuration that cannot be safely fenced raises `SandboxRefusalError` at spawn time — there is **no silent fallback to an unfenced run**. Registering a project root that is `/`, `$HOME`, or a parent of either is refused. `curator.sandbox.allow_paths` entries covering home or root are refused.
   - **Environment scrubbing & isolated TMPDIR**: `SSH_AUTH_SOCK`, `SSH_AGENT_PID`, and `DYLD_*` are stripped from the curator process environment. `TMPDIR` points to an isolated per-turn directory under `<root>/.kettle/runtime/tmp/` (pruned after 24 hours and verified not to symlink outside the root).
   - **Unsandboxed mode (default)**: When containment is disabled (`curator.sandbox.enabled: false`, the default), write tiers are trusted rather than fenced; tool allowlists constrain binary names, not target file paths.
   - **Optional rules**: The profile includes `(deny file-link)` to block hard links out of root, and `(deny network-outbound (remote ip "localhost:PORT"))` to deny connecting to Kettle's loopback port. Each is tested once on this host and dropped (reported in `fence_gaps`) if the host Darwin release does not accept it.
   - **Known escape gaps**: While file writes outside permitted paths are contained, processes can escape containment through mechanisms not restricted by a write-only filesystem profile:
     - *Process escapes*: `launchctl submit`, AppleEvents via `osascript` / `open` to another application (e.g. Terminal), or connecting to an existing tmux or Docker socket can spawn uncontained processes outside the sandbox. Closing these requires `mach-lookup` denies calibrated against each CLI.
     - *Optional rule support*: If the host OS rejects `(deny file-link)` or loopback-port outbound denies, those rules are dropped, leaving hardlinks or loopback HTTP reachable unless patched.
     - *Codex Seatbelt nesting*: Codex applies its own Seatbelt to shell commands under `workspace-write`; running inside `sandbox-exec` generally prevents applying a second profile, so a wrapped Codex turn fails loudly with an error rather than escaping (unmeasured).
     - *claude_native mechanism*: Claude's native sandbox confines only shell commands; built-in Edit/Write tools remain outside it. It never reports `fenced`.
     - *~/.claude allowlist*: Session folder access (minus `memory/`) and CLI scratch dirs are allowlisted; if the CLI requires an unmeasured path, it fails with EPERM rather than silently escaping.
     - *Open residuals (security review, 2026-11-16)*: writes to `~/.claude.json*` (which carries `mcpServers` — a planted server runs in the user's next unfenced session), `~/.claude/shell-snapshots/` and `~/.claude/session-env/` (loaded before each Bash call) remain allowlisted pending a measured deny. Kettle's own `git` calls (`gitmap.py`, `survey.py`) run without env hardening, so a planted repo config or nested-repo hook could still fire. In-root prompt surfaces (`CLAUDE.md`, `AGENTS.md`, `.cursor/`, `.husky/`, `.pre-commit-config.yaml`, `lefthook.yml`) are writable by design — a turn can inject instructions into later sittings; treat their content as untrusted.

4. **Network access is not restricted.** Curator CLI processes require outbound internet access to communicate with upstream LLM provider APIs (Anthropic, OpenAI, Google, xAI). Kettle does not sever or filter host network connections for curator turns.

5. **Staged egress (no "never transmits" guarantee).** Kettle does not claim that a desk "never transmits". While Kettle itself sends no phone-home analytics, and curatorial actions stage outbound messages in `.kettle/outbound/` for explicit user approval before delivery, spawned provider CLIs transmit prompt data and file context to their respective model endpoints as an inherent part of their operation.

6. **Credential isolation.** Upstream API keys and provider tokens remain with the respective provider CLIs or user environment. Kettle does not store or read API credentials in its own configuration files.
