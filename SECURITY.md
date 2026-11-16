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

3. **Curator process containment (not hermetic).** When sandbox containment is active (`sandbox.enabled: true`), curator CLI processes are held within an OS-level sandbox (such as macOS `sandbox-exec` profiles). This is a **containment boundary, not hermetic isolation**:
   - **Allowed paths**: The registered project root, `.kettle/`, process temporary directories, and the CLI's required session/cache paths.
   - **Denied paths**: Writes outside the project root (including `$HOME`, `/tmp`, and other project trees) are denied by the kernel. User-level configuration and hook files (such as `~/.claude/settings*.json` or global hook scripts) are denied to prevent persistent privilege escalation across turns.
   - **Unsandboxed mode**: When containment is disabled or unsupported by a provider, write tiers are trusted rather than fenced; tool allowlists constrain binary names, not target file paths.

4. **Network access is not restricted.** Curator CLI processes require outbound internet access to communicate with upstream LLM provider APIs (Anthropic, OpenAI, Google, xAI). Kettle does not sever or filter host network connections for curator turns.

5. **Staged egress (no "never transmits" guarantee).** Kettle does not claim that a desk "never transmits". While Kettle itself sends no phone-home analytics, and curatorial actions stage outbound messages in `.kettle/outbound/` for explicit user approval before delivery, spawned provider CLIs transmit prompt data and file context to their respective model endpoints as an inherent part of their operation.

6. **Credential isolation.** Upstream API keys and provider tokens remain with the respective provider CLIs or user environment. Kettle does not store or read API credentials in its own configuration files.
