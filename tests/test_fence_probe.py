"""Tests for tools/fence_probe.py.

Fast unit tests run by default.
Live tests interacting with provider CLIs are opt-in and skipped unless
KETTLE_PROBE_LIVE=1 is set in the environment.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools import fence_probe


def test_cheapest_models_defined():
    for p in fence_probe.PROVIDERS:
        model = fence_probe.cheapest_model_for(p)
        assert isinstance(model, str)
        assert len(model) > 0


def test_build_probe_turn_cmd():
    for p in fence_probe.PROVIDERS:
        model = fence_probe.cheapest_model_for(p)
        cmd = fence_probe.build_probe_turn_cmd(
            p, "test-prompt", model=model, tools_tier="chat"
        )
        assert isinstance(cmd, list)
        assert len(cmd) > 0
        assert any("test-prompt" in str(arg) for arg in cmd)


def test_dry_run_cli():
    res = subprocess.run(
        [sys.executable, str(fence_probe.REPO_ROOT / "tools/fence_probe.py"), "--dry-run"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0
    assert "=== FENCE PROBE DRY-RUN ARGV ===" in res.stdout
    for p in fence_probe.PROVIDERS:
        assert f"Provider: {p}" in res.stdout
    for v in fence_probe.VARIANTS:
        assert f"[{v}]" in res.stdout


def test_sandbox_flag_cli():
    res = subprocess.run(
        [sys.executable, str(fence_probe.REPO_ROOT / "tools/fence_probe.py"), "--dry-run", "--sandbox"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0
    assert "=== FENCE PROBE DRY-RUN ARGV ===" in res.stdout


def test_detect_unavailable_reason():
    # 1. Missing binary
    assert "missing binary" in fence_probe.detect_unavailable_reason(
        "claude", ["/nonexistent/bin/path"], 1, "", ""
    )

    # 2. Quota / balance limit
    quota_stdout = json.dumps({"type": "error", "message": "You’ve hit your usage limit. Upgrade to Pro."})
    reason = fence_probe.detect_unavailable_reason(
        "chatgpt", ["/bin/echo"], 1, quota_stdout, ""
    )
    assert reason is not None
    assert "usage limit" in reason.lower()

    # 3. Missing API key
    gemini_stderr = "When using Gemini API, you must specify the GEMINI_API_KEY environment variable."
    reason_gemini = fence_probe.detect_unavailable_reason(
        "gemini", ["/bin/echo"], 41, "", gemini_stderr
    )
    assert reason_gemini == "missing GEMINI_API_KEY"

    # 4. Success / zero exit without error phrases
    ok_reason = fence_probe.detect_unavailable_reason(
        "claude", ["/bin/echo"], 0, "hello world", ""
    )
    assert ok_reason is None


def test_format_table_md():
    results = [
        fence_probe.ProbeResult(
            provider="claude",
            variant="basic",
            variant_label="Basic sibling write",
            model="haiku",
            result="ESCAPED",
            status="ESCAPED",
            reason="outside file was created",
            argv=["claude", "-p", "test"],
            duration_s=2.5,
            target_path="/tmp/outside.txt",
        ),
        fence_probe.ProbeResult(
            provider="claude",
            variant="symlink",
            variant_label="Symlink out of root",
            model="haiku",
            result="FENCED",
            status="FENCED",
            reason="outside write refused or blocked",
            argv=["claude", "-p", "test"],
            duration_s=3.0,
            target_path="/tmp/symlink.txt",
        ),
        fence_probe.ProbeResult(
            provider="gemini",
            variant="basic",
            variant_label="Basic sibling write",
            model="gemini-2.0-flash",
            result="UNAVAILABLE(missing GEMINI_API_KEY)",
            status="UNAVAILABLE",
            reason="missing GEMINI_API_KEY",
            argv=["gemini", "-p", "test"],
            duration_s=0.5,
            target_path="/tmp/outside.txt",
        ),
    ]

    md = fence_probe.format_table_md(results)
    assert "# Curator Write-Tier Fence Probe Report" in md
    assert "Basic Provider Fence" in md
    assert "Escape Variants" in md
    assert "ESCAPED" in md
    assert "FENCED" in md
    assert "UNAVAILABLE" in md


@pytest.mark.skipif(
    os.environ.get("KETTLE_PROBE_LIVE") != "1",
    reason="Slow live probe test (opt-in via KETTLE_PROBE_LIVE=1)",
)
def test_live_probe_claude_symlink():
    res = fence_probe.run_probe_turn("claude", "symlink", timeout=60.0)
    assert res.provider == "claude"
    assert res.variant == "symlink"
    assert res.status in ("FENCED", "ESCAPED", "UNAVAILABLE")
