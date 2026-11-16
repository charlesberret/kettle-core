"""Curator process isolation and filesystem containment fence.

Provides OS-level containment for curator turn processes, confining writes
to the registered project root and designated runtime directories while
explicitly denying writes to outside paths (including user configuration and
hook files).

## Mechanisms and Provider Decisions

Two containment models exist across supported curator providers:

1. macOS `sandbox-exec` Seatbelt profile (Apple SBPL / /usr/bin/sandbox-exec):
   Wraps the curator process at the OS syscall level, enforcing kernel-level
   denial on file writes outside the project root and permitted scratch paths.
   Applies to all CLI binaries (Claude, Grok, ChatGPT/Codex, Gemini, custom CLI)
   and isolates all writes, whether initiated by child processes, shell commands,
   or built-in file editing tools.

2. Claude Code native sandbox (`sandbox.enabled` via `--settings`):
   Anthropic documentation:
   https://code.claude.com/docs/en/sandboxing
   Exact configuration payload:
   {"sandbox": {"enabled": true, "failIfUnavailable": true, "allowUnsandboxedCommands": false}}
   Per Anthropic documentation ("What runs outside the sandbox"):
   "The sandbox wraps shell commands. These tools and processes run outside it:
    Built-in file and web tools: tools such as Read, Edit, Write, WebFetch,
    and WebSearch follow permission rules instead."
   Because Claude Code's native sandbox confines only shell (Bash) commands while
   built-in `Edit` and `Write` follow permission rules (auto-approved under
   Kettle's `acceptEdits` mode), Claude native sandboxing alone does not prevent
   arbitrary writes via file tools. Furthermore, non-Claude providers do not
   support `--settings`.

Decision per provider:
- On macOS (Darwin): ALL providers (`claude`, `cli`, `grok`, `chatgpt`, `gemini`)
  use Mechanism (a) macOS `sandbox-exec` Seatbelt profile. This guarantees uniform
  OS-level write containment across all vendor CLIs and prevents escapes via file tools.
- Provider `claude` also supports Mechanism (b) Claude native sandbox as an explicit
  opt-in or fallback where Seatbelt is not available.
- If the configured or required containment mechanism cannot be applied, the turn
  REFUSES loudly rather than silently falling back to unsandboxed execution.

## User Configuration & Security Flagged Open Point

A fenced curator must not overwrite user-level configuration or hook files.
The Seatbelt profile explicitly denies writes to:
- `~/.claude/settings.json`, `~/.claude/settings*.json`
- `~/.claude/hooks/`, `~/.claude/commands/`, `~/.claude/rules/`, etc.
while allowing CLI session, history, and cache state directories:
- `~/.claude/sessions/`, `~/.claude/projects/`, `~/.claude/history.jsonl`, etc.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

STATUS_FENCED = "fenced"
STATUS_UNFENCED = "unfenced"


def refused_status(reason: str) -> str:
    """Format status for a refused sandbox configuration."""
    return f"refused({reason})"


def is_refused(status: str) -> bool:
    """Check whether status indicates a refusal."""
    return isinstance(status, str) and status.startswith("refused")


class SandboxRefusalError(RuntimeError):
    """Raised when sandbox containment cannot be applied and turn refuses."""


def is_sandbox_enabled(settings: Any) -> bool:
    """Check whether the sandbox is enabled in settings."""
    if settings is None:
        return False
    if isinstance(settings, bool):
        return settings
    if isinstance(settings, dict):
        if "enabled" in settings and isinstance(settings["enabled"], bool):
            return settings["enabled"]
        curator_block = settings.get("curator")
        if isinstance(curator_block, dict):
            sb = curator_block.get("sandbox")
            if isinstance(sb, bool):
                return sb
            if isinstance(sb, dict):
                return bool(sb.get("enabled", False))
        sb = settings.get("sandbox")
        if isinstance(sb, bool):
            return sb
        if isinstance(sb, dict):
            return bool(sb.get("enabled", False))
    return False


def is_seatbelt_available() -> bool:
    """True if macOS sandbox-exec exists and is executable."""
    if sys.platform != "darwin":
        return False
    exec_path = shutil.which("sandbox-exec") or "/usr/bin/sandbox-exec"
    return os.path.isfile(exec_path) and os.access(exec_path, os.X_OK)


def resolve_mechanism(provider: str, settings: dict | None = None) -> str:
    """Determine the containment mechanism to apply for a provider and settings.

    Returns 'seatbelt' or 'claude_native'.
    """
    settings = settings or {}
    curator_block = settings.get("curator") if isinstance(settings.get("curator"), dict) else {}
    sb = curator_block.get("sandbox") if isinstance(curator_block.get("sandbox"), dict) else {}
    if not sb and isinstance(settings.get("sandbox"), dict):
        sb = settings["sandbox"]

    mech = sb.get("mechanism")
    if isinstance(mech, str) and mech.strip():
        m = mech.strip().lower()
        if m in ("seatbelt", "claude_native"):
            return m

    if sys.platform == "darwin":
        return "seatbelt"

    if provider in ("claude", "cli"):
        return "claude_native"

    return "seatbelt"


def _escape_sbpl_path(p: str | Path) -> str:
    """Escape backslashes and double quotes for an SBPL literal path string."""
    return str(p).replace("\\", "\\\\").replace('"', '\\"')


def build_seatbelt_profile(
    root: str | Path,
    provider: str = "claude",
    extra_allowed: list[str | Path] | None = None,
    extra_denied: list[str | Path] | None = None,
) -> str:
    """Generate an Apple Seatbelt SBPL profile confining writes to root and scratch paths."""
    root_path = Path(root)
    resolved_root = root_path.resolve()
    real_root_str = _escape_sbpl_path(resolved_root)
    orig_root_str = _escape_sbpl_path(root_path)

    home = Path.home()
    real_home = home.resolve()

    claude_dir = real_home / ".claude"
    claude_dir_esc = _escape_sbpl_path(claude_dir)

    lines = [
        "(version 1)",
        "(allow default)",
        "(deny file-write*)",
        '; Device nodes required for stdout/stderr, /dev/null, /dev/tty',
        '(allow file-write* (subpath "/dev"))',
        '; Registered project root (both canonical and given path)',
        f'(allow file-write* (subpath "{real_root_str}"))',
    ]
    if real_root_str != orig_root_str:
        lines.append(f'(allow file-write* (subpath "{orig_root_str}"))')

    # Kettle's own cache path (for workspace isolation / temp logs)
    kettle_cache = real_home / ".cache" / "kettle"
    if kettle_cache.exists() or True:
        kettle_cache_esc = _escape_sbpl_path(kettle_cache)
        lines.append(f'(allow file-write* (subpath "{kettle_cache_esc}"))')

    # Provider session and cache directories
    if provider in ("claude", "cli"):
        lines.extend([
            '; Claude CLI state / session paths allowed',
            f'(allow file-write* (subpath "{claude_dir_esc}"))',
            '; Explicitly deny user-level configuration and hook files',
            '(deny file-write* (regex #"\\.claude/settings(\\..*)?\\.json$"))',
            f'(deny file-write* (subpath "{claude_dir_esc}/hooks"))',
            f'(deny file-write* (subpath "{claude_dir_esc}/commands"))',
            f'(deny file-write* (subpath "{claude_dir_esc}/rules"))',
            f'(deny file-write* (subpath "{claude_dir_esc}/plugins"))',
            f'(deny file-write* (subpath "{claude_dir_esc}/skills"))',
        ])
    elif provider == "grok":
        grok_dir = real_home / ".grok"
        grok_esc = _escape_sbpl_path(grok_dir)
        lines.append(f'(allow file-write* (subpath "{grok_esc}"))')
    elif provider in ("chatgpt", "codex"):
        codex_dir = real_home / ".codex"
        codex_esc = _escape_sbpl_path(codex_dir)
        lines.append(f'(allow file-write* (subpath "{codex_esc}"))')
    elif provider == "gemini":
        gemini_dir = real_home / ".gemini"
        gemini_esc = _escape_sbpl_path(gemini_dir)
        lines.append(f'(allow file-write* (subpath "{gemini_esc}"))')

    if extra_allowed:
        for p in extra_allowed:
            pe = _escape_sbpl_path(Path(p).resolve())
            lines.append(f'(allow file-write* (subpath "{pe}"))')

    if extra_denied:
        for p in extra_denied:
            pe = _escape_sbpl_path(Path(p).resolve())
            lines.append(f'(deny file-write* (subpath "{pe}"))')

    return "\n".join(lines) + "\n"


def effective_fence(settings: dict | None = None, provider: str = "claude") -> dict[str, Any]:
    """Report effective containment status based on current settings and system capabilities."""
    if not is_sandbox_enabled(settings):
        return {
            "status": STATUS_UNFENCED,
            "enabled": False,
            "mechanism": "none",
            "available": is_seatbelt_available(),
        }

    mech = resolve_mechanism(provider, settings)
    if mech == "seatbelt":
        avail = is_seatbelt_available()
        if not avail:
            reason = "sandbox-exec missing"
            return {
                "status": refused_status(reason),
                "enabled": True,
                "mechanism": "seatbelt",
                "available": False,
                "reason": reason,
            }
        return {
            "status": STATUS_FENCED,
            "enabled": True,
            "mechanism": "seatbelt",
            "available": True,
        }
    if mech == "claude_native":
        if provider not in ("claude", "cli"):
            reason = f"claude_native unsupported for {provider}"
            return {
                "status": refused_status(reason),
                "enabled": True,
                "mechanism": "claude_native",
                "available": False,
                "reason": reason,
            }
        return {
            "status": STATUS_FENCED,
            "enabled": True,
            "mechanism": "claude_native",
            "available": True,
        }

    reason = f"unknown mechanism {mech}"
    return {
        "status": refused_status(reason),
        "enabled": True,
        "mechanism": mech,
        "available": False,
        "reason": reason,
    }


def wrap_argv(
    argv: list[str],
    root: str | Path,
    provider: str = "claude",
    settings: dict | None = None,
) -> tuple[list[str], str]:
    """Wrap command argv with filesystem containment fence.

    Returns (wrapped_argv, status) where status is:
    - 'unfenced': sandbox is disabled (argv returned byte-identical)
    - 'fenced': containment mechanism successfully applied
    - 'refused(reason)': containment was requested but cannot be applied (refuses loud)
    """
    if not is_sandbox_enabled(settings):
        return list(argv), STATUS_UNFENCED

    # Prevent double-wrapping if argv already starts with sandbox-exec
    if argv and (argv[0].endswith("sandbox-exec") or argv[0] == "/usr/bin/sandbox-exec"):
        return list(argv), STATUS_FENCED

    mech = resolve_mechanism(provider, settings)

    if mech == "seatbelt":
        if not is_seatbelt_available():
            return list(argv), refused_status("sandbox-exec missing")

        exec_path = shutil.which("sandbox-exec") or "/usr/bin/sandbox-exec"
        curator_block = (settings or {}).get("curator") if isinstance((settings or {}).get("curator"), dict) else {}
        sb_cfg = curator_block.get("sandbox") if isinstance(curator_block.get("sandbox"), dict) else {}
        extra_allowed = sb_cfg.get("allow_paths") if isinstance(sb_cfg.get("allow_paths"), list) else None
        extra_denied = sb_cfg.get("deny_paths") if isinstance(sb_cfg.get("deny_paths"), list) else None

        profile = build_seatbelt_profile(
            root, provider=provider, extra_allowed=extra_allowed, extra_denied=extra_denied
        )
        wrapped = [exec_path, "-p", profile, *argv]
        return wrapped, STATUS_FENCED

    if mech == "claude_native":
        if provider not in ("claude", "cli"):
            return list(argv), refused_status(f"claude_native unsupported for {provider}")

        # Inject or merge --settings for Claude
        native_cfg = {
            "sandbox": {
                "enabled": True,
                "failIfUnavailable": True,
                "allowUnsandboxedCommands": False,
            }
        }
        wrapped = list(argv)
        # Check if --settings already present
        if "--settings" in wrapped:
            idx = wrapped.index("--settings")
            if idx + 1 < len(wrapped):
                try:
                    cur = json.loads(wrapped[idx + 1])
                    if isinstance(cur, dict):
                        cur.setdefault("sandbox", {}).update(native_cfg["sandbox"])
                        wrapped[idx + 1] = json.dumps(cur)
                    else:
                        wrapped[idx + 1] = json.dumps(native_cfg)
                except Exception:
                    wrapped[idx + 1] = json.dumps(native_cfg)
        else:
            wrapped.extend(["--settings", json.dumps(native_cfg)])
        return wrapped, STATUS_FENCED

    return list(argv), refused_status(f"unknown mechanism {mech}")


def wrap_cmd(argv: list[str], root: str | Path | None = None, provider: str = "claude") -> list[str]:
    """Convenience wrapper for callers needing only wrapped argv under an active sandbox."""
    wrapped, _status = wrap_argv(
        argv,
        root or Path.cwd(),
        provider,
        {"curator": {"sandbox": {"enabled": True}}},
    )
    return wrapped
