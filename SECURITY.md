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

Kettle is a single-user, local-first application. (verified: docs/PLATFORMS.md:71 "single-user, loopback-only"; README.md:3 "local-first review desk"; docs/REVIEW.md:9,73) Its server is intended to bind
only to `127.0.0.1` (verified: hardcoded `ThreadingHTTPServer(("127.0.0.1", port), Handler)` kettle/server.py:3391, :3523–3528; no --host flag in kettle/cli.py); file operations must remain fenced to registered roots (verified: `safe_path` raises PermissionError "path outside allowed roots" kettle/server.py:799–814; `allowed_roots()` = base + registered project roots :790–796; 403 `unsafe_path` :2225); and
provider credentials remain with the provider CLI (verified: providers spawned via `subprocess.Popen` with `curator_env()` env passthrough kettle/runtime.py:615–618, 1013–1014; provider key names appear only in `AUTH_HINT` diagnostics kettle/curator.py:96–100 — no credential reads elsewhere in kettle/). Remote or multi-user
deployment is not currently supported. (verified: hardcoded loopback bind kettle/server.py:3391; "Remote / multi-user… out of scope" docs/AUTH-TOKEN.md:102–104; ROADMAP.md:49,98)
