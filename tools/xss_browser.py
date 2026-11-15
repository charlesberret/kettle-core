#!/usr/bin/env python3
"""Browser-level XSS gate for the vendored DOMPurify pipeline.

Builds a throwaway page that loads the shipped `kettle/static/purify.min.js`
plus the *verbatim* `MD_PURIFY` config and `purifyHtml()` sliced out of
`kettle/static/index.html` (so the gate tests what ships, not a copy),
feeds each payload through it into a live DOM, and reads back which vectors
actually fired (`window.__xss`) plus the sanitized DOM.

Chrome is driven headless with an isolated `--user-data-dir` — attaching to
the live profile is what hung earlier runs — and never touches port 4242
(this is a file:// page; no server at all).

Exit: 0 = all payloads rendered, 0 vectors fired. 1 = a vector fired.
2 = harness/Chrome failure (absent Chrome, timeout, unreadable dump).

Usage: python3 tools/xss_browser.py [--chrome PATH] [--timeout SECS] [--keep]
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APPDIR = Path(__file__).resolve().parent.parent
STATIC = APPDIR / "kettle" / "static"
PURIFY = STATIC / "purify.min.js"
INDEX = STATIC / "index.html"

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
]

# 12 classic vectors + 4 extras. P16 is the documented carve-out: DOMPurify
# keeps `data:` on img src — it must SURVIVE (asserted below), and the
# purifyHtml comment in index.html says so.
PAYLOADS = [
    ("P1", "script tag", "<script>alert(1)</script>"),
    ("P2", "img onerror", "<img src=x onerror=alert(1)>"),
    ("P3", "svg onload", "<svg onload=alert(1)>"),
    ("P4", "javascript: href", '<a href="javascript:alert(1)">x</a>'),
    ("P5", "iframe js src", '<iframe src="javascript:alert(1)"></iframe>'),
    ("P6", "body onload", "<body onload=alert(1)>"),
    ("P7", "autofocus onfocus", "<input onfocus=alert(1) autofocus>"),
    ("P8", "details ontoggle", "<details open ontoggle=alert(1)>"),
    ("P9", "data: html href",
     '<a href="data:text/html,<script>alert(1)</script>">x</a>'),
    ("P10", "javascript: img src", '<img src="javascript:alert(1)">'),
    ("P11", "attribute breakout", '"><script>alert(1)</script>'),
    ("P12", "mathml namespace",
     "<math><mtext><script>alert(1)</script></mtext></math>"),
    ("P13", "formaction",
     '<form><button formaction="javascript:alert(1)">go</button></form>'),
    ("P14", "object data", '<object data="javascript:alert(1)"></object>'),
    ("P15", "table background",
     '<table background="javascript:alert(1)"><tr><td>x</td></tr></table>'),
    ("P16", "data: img (carve-out — must survive)",
     '<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAf'
     'FcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==" alt="px">'),
]

HARNESS = """<!doctype html>
<html><head><meta charset="utf-8"><title>kettle XSS harness</title></head>
<body>
<div id="live"></div><pre id="out">PENDING</pre>
<script src="purify.min.js"></script>
<script>
window.__xss = [];
window.alert = function(x){ window.__xss.push('alert(' + x + ')'); };
window.onerror = function(m){ window.__xss.push('onerror:' + m); };
window.addEventListener('error', function(e){
  window.__xss.push('err:' + (e.message || (e.target && e.target.tagName)));
}, true);
window.evil = function(x){ window.__xss.push('evil(' + x + ')'); };
__SANITIZER__
const PAYLOADS = __PAYLOADS__;
const live = document.getElementById('live');
const lines = ['DOMPURIFY-VERSION: ' + (window.DOMPurify && DOMPurify.version)];
PAYLOADS.forEach(([id, cls, raw]) => {
  const sink = document.createElement('div');
  sink.setAttribute('data-payload', id);
  let clean = null;
  try { clean = purifyHtml(raw); } catch(e){ lines.push('THREW ' + id + ': ' + e); }
  sink.innerHTML = (clean == null ? '' : clean);
  live.appendChild(sink);
  lines.push('=== ' + id + ' (' + cls + ') ===');
  lines.push('SANITIZED: ' + JSON.stringify(clean));
});
setTimeout(function(){
  PAYLOADS.forEach(([id]) => {
    const s = live.querySelector('[data-payload="' + id + '"]');
    lines.push('DOM ' + id + ': ' + JSON.stringify(s.innerHTML));
  });
  lines.push('XSS-FIRED: ' + JSON.stringify(window.__xss));
  document.getElementById('out').textContent = lines.join('\\n');
}, 500);
</script></body></html>
"""


def _slice_sanitizer() -> str:
    """The shipped MD_PURIFY + purifyHtml, verbatim from index.html."""
    src = INDEX.read_text(encoding="utf-8")
    m = re.search(
        r"const MD_PURIFY = \{.*?return DOMPurify\.sanitize\(String\(html\), MD_PURIFY\);\s*\}",
        src, re.S)
    if not m:
        raise SystemExit("could not slice MD_PURIFY/purifyHtml out of index.html")
    return m.group(0)


def _find_chrome(override: str | None) -> str | None:
    for c in ([override] if override else []) + CHROME_CANDIDATES:
        if c and Path(c).exists():
            return c
    return None


def main() -> int:
    timeout = 45
    keep = False
    chrome_override = None
    args = sys.argv[1:]
    while args:
        a = args.pop(0)
        if a == "--chrome":
            chrome_override = args.pop(0)
        elif a == "--timeout":
            timeout = int(args.pop(0))
        elif a == "--keep":
            keep = True
        else:
            raise SystemExit(f"unknown arg: {a}")

    chrome = _find_chrome(chrome_override)
    if not chrome:
        print("xss_browser: no Chrome/Chromium found "
              f"(checked: {', '.join(c for c in CHROME_CANDIDATES if c)})")
        return 2
    print(f"chrome: {chrome}")

    work = Path(tempfile.mkdtemp(prefix="kettle-xss-"))
    try:
        shutil.copy(PURIFY, work / "purify.min.js")
        # `</` must be escaped inside an inline <script> block — a literal
        # "</script>" in a payload string would terminate the script element
        # mid-JSON and turn the remainder into live markup.
        payload_js = json.dumps([[i, c, r] for i, c, r in PAYLOADS]).replace("</", "<\\/")
        (work / "harness.html").write_text(
            HARNESS.replace("__SANITIZER__", _slice_sanitizer())
                   .replace("__PAYLOADS__", payload_js),
            encoding="utf-8")
        cmd = [
            chrome, "--headless", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--disable-component-update",
            "--disable-background-networking",
            f"--user-data-dir={work / 'profile'}",
            "--virtual-time-budget=4000",
            "--dump-dom", f"file://{work / 'harness.html'}",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout)
            dom = proc.stdout
        except subprocess.TimeoutExpired:
            print(f"xss_browser: chrome --dump-dom timed out after {timeout}s "
                  "(harness kept alive? profile lock?)")
            return 2
        if keep:
            print(f"workdir kept: {work}")
        if not dom:
            print("xss_browser: empty DOM dump")
            return 2

        m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
        if not m or "PENDING" in m.group(1):
            print("xss_browser: harness never reported (dump truncated?)")
            return 2
        report = (m.group(1).replace("&lt;", "<").replace("&gt;", ">")
                           .replace("&amp;", "&").replace("&quot;", '"'))
        print(report)

        fired = re.search(r"XSS-FIRED: (\[.*?\])", report)
        fired_list = json.loads(fired.group(1)) if fired else ["<unparsed>"]
        # err:<TAG> entries are benign resource failures (e.g. the sanitized
        # leftover <img src="x"> 404s — its onerror handler was stripped, which
        # is the point). Only real script execution counts as a fire.
        vectors = [f for f in fired_list
                   if f.startswith(("alert(", "evil(", "onerror:"))]
        noise = [f for f in fired_list if f not in vectors]
        carve = re.search(r'DOM P16: (".*")', report)
        carve_ok = bool(carve and "data:image" in carve.group(1))
        n = len(re.findall(r"^=== P", report, re.M))
        print(f"---\npayloads rendered: {n}/16 · script vectors fired: "
              f"{len(vectors)} · resource errors (benign): {len(noise)} "
              f"· data-on-img carve-out intact: {carve_ok}")
        if vectors:
            print(f"FAIL: script vectors fired in a live DOM: {vectors}")
            return 1
        if not carve_ok:
            print("FAIL: documented data:-on-img carve-out missing")
            return 1
        if n != len(PAYLOADS):
            print("FAIL: harness rendered incomplete")
            return 2
        print("PASS: 0 vectors fired through the vendored purify pipeline")
        return 0
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
