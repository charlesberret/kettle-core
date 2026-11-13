"""Frontend syntax gate.

static/index.html is run-critical: a syntax error anywhere in its single 3,300-line
inline script prevents even the error handler's own registration, producing the
blank-window-with-no-repair-path CLAUDE.md warns about (brief 08). There is no build
step, so nothing else parses the JS before a user loads it.

This gate extracts every inline <script> block from index.html plus every .js file
shipped under static/ and runs `node --check` (syntax only) on each. Where node is on
PATH it fails loudly on a syntax error; where node is absent it skips with an honest
message rather than passing silently.
"""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "kettle" / "static"
INDEX = STATIC / "index.html"

# Inline scripts only: a <script ...> with no src= attribute, capturing its body.
_INLINE_SCRIPT = re.compile(
    r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE
)

NODE = shutil.which("node")


def inline_scripts(html: str):
    """(index, source) for each non-empty inline <script> block in the HTML."""
    blocks = []
    for i, m in enumerate(_INLINE_SCRIPT.finditer(html)):
        body = m.group(1)
        if body.strip():
            blocks.append((i, body))
    return blocks


def function_source(html: str, name: str) -> str:
    """Return one top-level JS function through the next function declaration."""
    match = re.search(
        rf"(?:^|\n)(?:async\s+)?function\s+{re.escape(name)}\s*\([^)]*\)\s*\{{"
        rf".*?(?=\n(?:async\s+)?function\s+[A-Za-z_$]|\Z)",
        html,
        re.DOTALL,
    )
    if not match:
        raise AssertionError(f"missing top-level JavaScript function {name}()")
    return match.group(0)


def node_check(source: str) -> subprocess.CompletedProcess:
    """Run `node --check` over source; returns the completed process."""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".js", delete=False, encoding="utf-8"
    ) as fh:
        fh.write(source)
        tmp = fh.name
    try:
        return subprocess.run(
            [NODE, "--check", tmp], capture_output=True, text=True
        )
    finally:
        Path(tmp).unlink(missing_ok=True)


class SittingUiConventions(unittest.TestCase):
    """docs/UI.md type hierarchy must stay wired in static/index.html.

    Guards against new panes defaulting to body-white while chrome is gray.
    """

    def test_type_role_tokens_defined(self):
        css = INDEX.read_text(encoding="utf-8")
        for token in (
            "--text-heading",
            "--text-label",
            "--text-secondary",
            "--text-primary",
            "--text-muted",
            "--text-link",
        ):
            self.assertIn(token, css, f"missing type token {token} (see docs/UI.md)")

    def test_type_labels_mix_toward_bg_not_alias_dim(self):
        """Labels must stay gray even when --muted equals --fg (theme defaults)."""
        css = INDEX.read_text(encoding="utf-8")
        # Extract :root block roughly
        self.assertIn("color-mix(in srgb, var(--fg)", css)
        self.assertRegex(
            css,
            r"--text-label:\s*color-mix\(in srgb,\s*var\(--fg\)",
            "--text-label must color-mix toward bg, not alias --dim",
        )
        self.assertNotRegex(
            css,
            r"--text-label:\s*var\(--dim\)",
            "--text-label must not be a bare --dim alias",
        )

    def test_desk_brief_ask_blockquote_and_body(self):
        """Right-pane brief: ask as block-quote lead; body as secondary brief text."""
        css = INDEX.read_text(encoding="utf-8")
        self.assertIn("id=\"desk-brief\"", INDEX.read_text(encoding="utf-8"))
        self.assertIn("id=\"takeaway\"", INDEX.read_text(encoding="utf-8"))
        self.assertIn("id=\"ritual\"", INDEX.read_text(encoding="utf-8"))
        self.assertRegex(
            css,
            r"\.brief-ask[^{]*\{[^}]*border-left",
            "brief-ask must be block-quote styled (plugin Desk)",
        )
        # Ritual is framed by drag bars above (#divBrief) and below (#divDesk)
        html = INDEX.read_text(encoding="utf-8")
        self.assertIn('id="divBrief"', html)
        self.assertIn('id="divDesk"', html)
        self.assertLess(html.index('id="divBrief"'), html.index('id="ritual"'))
        self.assertLess(html.index('id="ritual"'), html.index('id="divDesk"'))
        # Reload button stays removed; agent bar sits under chat entry
        html = INDEX.read_text(encoding="utf-8")
        self.assertNotIn("id=\"reloadbtn\"", html)
        self.assertIn("id=\"agentbar\"", html)
        self.assertIn("id=\"ctxbar\"", html)
        self.assertLess(html.index("id=\"chatin\""), html.index("id=\"agentbar\""))
        self.assertLess(html.index("id=\"model\""), html.index("id=\"ctxbar\""))
        self.assertLess(html.index("id=\"ctxbar\""), html.index("id=\"agentsettings\""))
        # model/ctx/settings live inside agentbar (bottom of right pane)
        self.assertLess(html.index("id=\"agentbar\""), html.index("id=\"model\""))
        # Project selector lives in the right desk pane; git heatmap fills the row gap
        self.assertIn("id=\"desk-proj\"", html)
        self.assertIn("id=\"gitmap\"", html)
        self.assertLess(html.index("id=\"proj\""), html.index("id=\"gitmap\""))
        # Renderer + lifecycle layers present (methodical git strip)
        self.assertIn("function renderGitMap", html)
        self.assertIn("function refreshGitMap", html)
        self.assertIn("function gitMapEmptyGrid", html)
        self.assertIn("/api/git/activity", html)
        self.assertLess(html.index("id=\"desk-proj\""), html.index("id=\"desk-brief\""))
        self.assertLess(html.index("id=\"approve\""), html.index("id=\"comment\""))
        self.assertLess(html.index("id=\"comment\""), html.index("id=\"sweepbtn\""))

    def test_left_file_info_box(self):
        """Bottom-left info pane: status/path/changes under the queue."""
        html = INDEX.read_text(encoding="utf-8")
        self.assertIn('id="meta"', html)
        self.assertIn('id="metadl"', html)
        self.assertIn('id="metaedit"', html)
        self.assertIn('id="divQ"', html)
        # Info sits after the queue in the left column
        self.assertLess(html.index('id="queue"'), html.index('id="meta"'))
        self.assertLess(html.index('id="meta"'), html.index('id="mid"'))
        css = html
        self.assertRegex(css, r"#meta\s*\{[^}]*border-top")
        # Field names: gray body text (not all-caps header labels)
        self.assertRegex(css, r"\.meta-k[^{]*\{[^}]*--text-secondary")
        self.assertIn("metaRow('status'", html)
        self.assertIn("metaRow('needs'", html)

    def test_diff_badges_colored_globally(self):
        css = INDEX.read_text(encoding="utf-8")
        self.assertRegex(css, r"\.qdiff\s+\.add[^{]*\{[^}]*--good")
        self.assertRegex(css, r"\.qdiff\s+\.del[^{]*\{[^}]*--warn")


class ViewportRitualRegressionBar(unittest.TestCase):
    """Structural CI bar for the canonical reference-web sitting state machine.

    These checks do not claim a manual provider/browser walkthrough. They make
    accidental deletion or disconnection of a founding/sitting step fail the
    ordinary core suite, giving every adapted viewport a stable baseline.
    """

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def function(self, name: str) -> str:
        return function_source(self.html, name)

    def test_founding_routes_form_one_reference_web_chain(self):
        self.assertIn("'/api/interview'", self.function("ivTurn"))

        propose = self.function("finishInterview")
        self.assertIn("'/api/propose'", propose)
        self.assertIn("enterProposing(pid)", propose)

        approve = self.function("approve")
        self.assertIn("'/api/approve'", approve)
        self.assertIn("isProposalEntry(cur)", approve)
        self.assertIn("foundFromProposal()", approve)

        found = self.function("foundFromProposal")
        self.assertIn("'/api/found'", found)
        self.assertIn("revealQueue(pid", found)

    def test_proposal_phase_keeps_the_found_action_visible(self):
        """Pressing Approve on a proposal founds the desk — that must still read.

        The button used to say "Found Desk" while proposing, so the label itself
        warned that this press was the big one. The 2026-10-01 copy pass retired that
        label: it now reads Approve in both states. The CSS promotion is therefore the
        ONLY thing left distinguishing them, which makes this assertion load-bearing
        rather than decorative — if the rule goes, nothing on the control says that
        pressing it founds the desk.
        """
        self.assertRegex(
            self.html,
            r"body\.proposing\s+#approve\s*\{",
            "proposal phase must visibly promote the action that founds the desk",
        )
        proposing = self.function("setProposingChrome")
        self.assertIn("classList.toggle('proposing'", proposing)
        self.assertNotIn("pointerEvents = 'none'", proposing)
        # Label and tooltip both come from the catalog, with the shipped strings as the
        # fallback for a sitting that could not load /ui-copy.js.
        guide = self.function("showProposalGuide")
        self.assertIn("uic('approveLabelFounding', 'Approve')", guide)
        self.assertIn("uic('approveHintFounding',", guide)

    def test_found_desk_is_retired_from_the_sitting(self):
        """The control label was retired on 2026-10-01; "found" survives as the verb."""
        self.assertNotIn("Found Desk", self.html)

    def test_agent_chat_renders_gfm(self):
        """Agent bubbles must paint GFM (headings, lists, task ticks), not raw markdown."""
        html = INDEX.read_text(encoding="utf-8")
        fill = function_source(html, "fillAgentMarkdown")
        self.assertIn("_mdHtml", fill)
        self.assertIn("purifyHtml", fill)
        self.assertIn("marked.parse", function_source(html, "_mdHtml"))
        add = function_source(html, "addMsg")
        self.assertIn("fillAgentMarkdown", add)
        stream = function_source(html, "pipeStream")
        self.assertIn("fillAgentMarkdown", stream)
        self.assertRegex(html, r"\.msg\.agent\.md\s*\{")
        self.assertIn("ui-2026-09-27a", html)

    def test_markdown_is_sanitized_as_a_string_before_it_reaches_the_dom(self):
        """Assigning marked output to innerHTML and cleaning the node afterwards is
        too late: parsing already queued <img onerror> handlers. Every markdown
        sink must assign a purifyHtml() result, and DOMPurify must never be fed a
        live node's innerHTML."""
        html = self.html
        self.assertNotRegex(html, r"innerHTML\s*=\s*(?:marked\.parse|_mdHtml)\(")
        self.assertNotRegex(html, r"DOMPurify\.sanitize\(\s*\w+\.innerHTML")
        self.assertNotIn("sanitizeRender", html)
        purify = self.function("purifyHtml")
        self.assertIn("DOMPurify.sanitize(", purify)
        self.assertIn("return null", purify)  # no blocklist fallback
        for name in ("fillAgentMarkdown", "renderMd"):
            src = self.function(name)
            with self.subTest(sink=name):
                self.assertIn("purifyHtml(_mdHtml(", src)
                for m in re.finditer(r"(\w+)\.innerHTML\s*=\s*([^;]+);", src):
                    self.assertNotIn("marked", m.group(2))
                    self.assertNotIn("_mdHtml", m.group(2))

    def test_markdown_sanitizer_drops_id_attributes(self):
        """$() is getElementById; a file's <div id="chat"> must not capture the sitting."""
        m = re.search(r"const MD_PURIFY = \{(.*?)\n\};", self.html, re.DOTALL)
        self.assertIsNotNone(m)
        attrs = re.search(r"ALLOWED_ATTR:\s*\[(.*?)\]", m.group(1), re.DOTALL).group(1)
        self.assertNotIn("'id'", attrs)
        self.assertIn("SANITIZE_NAMED_PROPS: true", m.group(1))

    @unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
    def test_uri_regexp_rejects_script_and_data_schemes_outside_the_img_carve_out(self):
        """Pin the sanitizer's URI contract (Q10 found the comment overstated it).

        ALLOWED_URI_REGEXP on its own admits only http(s)/mailto/relative/anchor —
        never javascript: or data:. The one data: survivor is DOMPurify's built-in
        DATA_URI_TAGS carve-out for media src, which is script-inert on <img>;
        the config comment must keep naming it, and no hook may quietly remove it.
        """
        m = re.search(r"(const MD_PURIFY = \{.*?\n\};)", self.html, re.DOTALL)
        self.assertIsNotNone(m, "missing MD_PURIFY sanitizer config")
        block = m.group(1)
        self.assertIn("DATA_URI_TAGS", block)
        self.assertNotIn("uponSanitize", block)
        self.assertNotIn("FORBID", block)
        script = "\n".join(
            [
                block,
                "const cases = [",
                '  ["https://example.com/a", true],',
                '  ["http://127.0.0.1:4242/x", true],',
                '  ["mailto:a@b.c", true],',
                '  ["/desk/file.md", true],',
                '  ["#section", true],',
                '  ["docs/readme.md", true],',
                '  ["javascript:alert(1)", false],',
                '  ["JaVaScRiPt:alert(1)", false],',
                '  ["data:image/png;base64,AAAA", false],',
                '  ["data:text/html;base64,AAAA", false],',
                '  ["vbscript:msgbox(1)", false],',
                '  ["file:///etc/passwd", false],',
                "];",
                "console.log(JSON.stringify(cases.map(([u, want]) => "
                "[u, want, MD_PURIFY.ALLOWED_URI_REGEXP.test(u)])));",
            ]
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(script)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [NODE, tmp], capture_output=True, text=True, check=False
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for uri, want, got in json.loads(proc.stdout.strip()):
            with self.subTest(uri=uri):
                self.assertEqual(
                    want, got, f"ALLOWED_URI_REGEXP verdict for {uri!r}"
                )

    def test_found_desk_announces_founded_only_when_the_core_says_so(self):
        found = self.function("foundFromProposal")
        self.assertIn("st.founded === true", found)
        self.assertLess(found.index("st.founded === true"), found.index("'— desk founded —'"))
        self.assertIn("enterProposing(pid)", found)          # failure keeps the proposal open
        self.assertIn("$('approve').disabled = true", found)  # no double Found Desk
        proposing = self.function("enterProposing")
        self.assertNotIn("isProposalEntry(e) && e.status !== 'approved')", proposing)

    def test_sitting_uses_the_cores_founded_predicate(self):
        load = self.function("loadProject")
        self.assertIn("ivst.founded", load)
        self.assertNotIn("const proposing = !hasContent", load)
        self.assertNotIn("const unfounded = !hasContent", load)

    def test_refused_api_calls_surface_instead_of_streaming_nothing(self):
        """After a core restart every call 403s with code auth; chat used to show an
        empty turn and sweep printed started/finished having done nothing."""
        stream = self.function("pipeStream")
        self.assertLess(stream.index("if(!r.ok) throw await apiErrorText(r)"),
                        stream.index("r.body.getReader()"))
        err = self.function("apiErrorText")
        self.assertIn("j.code === 'auth'", err)
        self.assertIn("reload", err)
        for name in ("jget", "jpost"):
            self.assertIn("apiErrorText(r)", self.function(name))

    def test_one_broken_desk_does_not_fail_the_sitting_boot(self):
        load = self.function("loadProject")
        i = load.index("jget('/api/queue?project='")
        self.assertIn("try {", load[max(0, i - 80):i])
        self.assertIn("this desk could not load", load)

    def test_founding_does_not_upgrade_gfm_into_a_card(self):
        """P4: interview is a conversation. The confirmation-card machinery is gone,
        not merely disconnected, and agent turns always paint display-only GFM."""
        for name in ("parseConfirmCard", "renderConfirmCard", "serializeConfirmCard",
                     "maybeUpgradeConfirmCard", "looksLikeConfirmCard", "growElaborate",
                     "ensureInterviewStartAnchor", "confirm-card", "cc-elab", "finish ✓"):
            with self.subTest(identifier=name):
                self.assertNotIn(name, self.html)
        self.assertIn("fillAgentMarkdown(agentNode, agentAcc)", self.function("pipeStream"))

    def test_activity_updates_chrome_and_compact_stays_connected(self):
        stream = self.function("pipeStream")
        self.assertIn("ev.t === 'activity'", stream)
        self.assertIn("setSpinLabel", stream)
        self.assertIn("'/api/compact'", self.function("runCompact"))

    def test_post_found_selection_skips_proposal_and_desk_apparatus(self):
        reveal = self.function("revealQueue")
        self.assertIn("opts.selectFirst", reveal)
        self.assertIn("select(", reveal)
        self.assertIn("!isProposalEntry(", reveal)
        for name in (
            "founding-answers.md",
            "PROJECT.md",
            "MEMORY.md",
            "FAMILIARITY.md",
            "SWEEP-ACTIONS.md",
            "review-program.md",
        ):
            self.assertIn(name, reveal)

    @unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
    def test_select_first_takes_the_content_row_when_a_proposal_is_pending_ahead(self):
        is_proposal_src = function_source(self.html, "isProposalEntry")
        reveal_queue_src = function_source(self.html, "revealQueue")
        script = "\n".join(
            [
                "let Q = null;",
                "const recorded = [];",
                "const entries = [",
                "  {",
                '    id: "desk-proposal",',
                '    status: "pending",',
                '    path: "/tmp/proj/.kettle/DESK-PROPOSAL.md",',
                '    founding_phase: "proposal",',
                '    title: "Proposal",',
                '    urgency: "now",',
                '    ask: ""',
                "  },",
                "  {",
                '    id: "alpha",',
                '    status: "pending",',
                '    path: "/tmp/proj/alpha.md",',
                '    title: "Alpha",',
                '    urgency: "now",',
                '    ask: "read"',
                "  }",
                "];",
                "async function jget(){ return { entries }; }",
                "function renderQueue(){}",
                "function addMsg(){}",
                "async function select(id){ recorded.push(id); }",
                "const document = { body: { classList: { remove(){} } } };",
                is_proposal_src,
                reveal_queue_src,
                "revealQueue('t', {selectFirst: true}).then(() => {",
                "  console.log(JSON.stringify(recorded));",
                "});",
            ]
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(script)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [NODE, tmp], capture_output=True, text=True, check=False
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.strip()), ["alpha"])

    @unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
    def test_select_first_keeps_a_corpus_file_sharing_an_apparatus_name(self):
        is_proposal_src = function_source(self.html, "isProposalEntry")
        reveal_queue_src = function_source(self.html, "revealQueue")
        script = "\n".join(
            [
                "let Q = null;",
                "const recorded = [];",
                "const entries = [",
                "  {",
                '    id: "projmd",',
                '    status: "pending",',
                '    path: "/tmp/proj/docs/PROJECT.md",',
                '    title: "Project notes",',
                '    urgency: "now",',
                '    ask: "read"',
                "  }",
                "];",
                "async function jget(){ return { entries }; }",
                "function renderQueue(){}",
                "function addMsg(){}",
                "async function select(id){ recorded.push(id); }",
                "const document = { body: { classList: { remove(){} } } };",
                is_proposal_src,
                reveal_queue_src,
                "revealQueue('t', {selectFirst: true}).then(() => {",
                "  console.log(JSON.stringify(recorded));",
                "});",
            ]
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(script)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [NODE, tmp], capture_output=True, text=True, check=False
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.strip()), ["projmd"])

    @unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
    def test_select_first_skips_a_pending_founding_answers_file(self):
        is_proposal_src = function_source(self.html, "isProposalEntry")
        reveal_queue_src = function_source(self.html, "revealQueue")
        script = "\n".join(
            [
                "let Q = null;",
                "const recorded = [];",
                "const entries = [",
                "  {",
                '    id: "answers",',
                '    status: "pending",',
                '    path: "/tmp/proj/.kettle/founding-answers.md",',
                '    title: "Answers",',
                '    urgency: "now",',
                '    ask: ""',
                "  },",
                "  {",
                '    id: "alpha",',
                '    status: "pending",',
                '    path: "/tmp/proj/alpha.md",',
                '    title: "Alpha",',
                '    urgency: "now",',
                '    ask: "read"',
                "  }",
                "];",
                "async function jget(){ return { entries }; }",
                "function renderQueue(){}",
                "function addMsg(){}",
                "async function select(id){ recorded.push(id); }",
                "const document = { body: { classList: { remove(){} } } };",
                is_proposal_src,
                reveal_queue_src,
                "revealQueue('t', {selectFirst: true}).then(() => {",
                "  console.log(JSON.stringify(recorded));",
                "});",
            ]
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(script)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [NODE, tmp], capture_output=True, text=True, check=False
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout.strip()), ["alpha"])

    @unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
    def test_select_first_puts_the_content_file_in_the_editor(self):
        """selectFirst loads the content file into #editor and hands it to renderMeta.

        The proposal and founding-answers.md are pending ahead of the content row.
        """
        is_proposal_src = function_source(self.html, "isProposalEntry")
        reveal_queue_src = function_source(self.html, "revealQueue")
        select_src = function_source(self.html, "select")
        script = "\n".join(
            [
                "let Q = null;",
                "let cur = null;",
                "let dirty = false;",
                "let PROJECT = 't';",
                "let pendingMsgs = [];",
                "let cachedLineCount = 0;",
                "const SETTINGS = { unwrap: false };",
                "const editor = { value: '', scrollTop: 0, style: {} };",
                "const meta = [];",
                "const entries = [",
                "  {",
                '    id: "desk-proposal",',
                '    status: "pending",',
                '    path: "/tmp/proj/.kettle/DESK-PROPOSAL.md",',
                '    founding_phase: "proposal",',
                '    title: "Proposal",',
                '    urgency: "now",',
                '    ask: ""',
                "  },",
                "  {",
                '    id: "answers",',
                '    status: "pending",',
                '    path: "/tmp/proj/.kettle/founding-answers.md",',
                '    title: "Answers",',
                '    urgency: "now",',
                '    ask: ""',
                "  },",
                "  {",
                '    id: "alpha",',
                '    status: "pending",',
                '    path: "/tmp/proj/alpha.md",',
                '    title: "Alpha",',
                '    urgency: "now",',
                '    ask: "read this first"',
                "  }",
                "];",
                "async function jget(url){",
                "  if(String(url).indexOf('/api/file') === 0) return { content: 'alpha body\\n' };",
                "  return { entries };",
                "}",
                "function $(id){",
                "  if(id === 'editor') return editor;",
                "  return { value: '', innerHTML: '', style: {}, textContent: '' };",
                "}",
                "function renderMeta(e){ meta.push(e); }",
                "function exitInterview(){}",
                "function setProposingChrome(){}",
                "function renderQueue(){}",
                "function commentMark(){}",
                "function setFname(){}",
                "function closeFind(){}",
                "function setDirty(){}",
                "function refreshMetaWords(){}",
                "function clearBand(){}",
                "function editorLineCount(){ return 1; }",
                "function setMode(){}",
                "function refreshEditorChrome(){}",
                "function addMsg(){}",
                "async function save(){}",
                "const document = { body: { classList: { remove(){} } } };",
                is_proposal_src,
                reveal_queue_src,
                select_src,
                "revealQueue('t', {selectFirst: true}).then(() => {",
                "  const last = meta[meta.length - 1] || {};",
                "  console.log(JSON.stringify({ value: editor.value, metaId: last.id || null }));",
                "});",
            ]
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(script)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [NODE, tmp], capture_output=True, text=True, check=False
            )
        finally:
            Path(tmp).unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout.strip())
        self.assertEqual(got["value"], "alpha body\n")
        self.assertEqual(got["metaId"], "alpha")


@unittest.skipIf(NODE is None, "node not on PATH — frontend syntax gate skipped")
class UiDebugMode(unittest.TestCase):
    """The copy inspector: off by default, and it never writes into the app."""

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def function(self, name):
        return function_source(self.html, name)

    def test_every_debug_rule_is_gated_behind_the_body_class(self):
        """Debug CSS must be inert in a normal sitting, not merely unused."""
        loose = []
        for line in self.html.splitlines():
            t = line.strip()
            if not t or t.startswith(("/*", "*", "//")):
                continue
            if ("uic-hot" in t or "uic-over" in t or "uidebug-ids" in t) and "{" in t:
                if "body.uidebug" not in t:
                    loose.append(t[:90])
        self.assertEqual([], loose, f"debug rules outside body.uidebug: {loose}")

    def test_debug_mode_is_off_unless_asked_for(self):
        """No persisted flag and no ?uidebug=1 means a normal sitting."""
        src = self.html
        self.assertNotIn("classList.add('uidebug')", src)  # only setUiDebug toggles it
        self.assertIn("q.get('uidebug') === '1'", src)
        self.assertIn("localStorage.getItem('kettleUiDebug')", src)
        # it is a per-viewer developer affordance, so it must not reach desk state
        self.assertNotIn("saveSettings({uiDebug", src)

    def test_edits_go_to_the_api_never_to_package_data(self):
        save = self.function("uidSave")
        self.assertIn("jpost('/api/ui-copy'", save)
        for forbidden in ("static/", "index.html", "ui-copy.json"):
            self.assertNotIn(forbidden, save)

    def test_no_drag_to_resize(self):
        """Size and placement are retuned through CSS tokens, not by dragging.

        A drag handle would imply the sitting can express any geometry; it cannot,
        and the value lives in a token either way.
        """
        for fn in ("uidRenderBadge", "uidHover", "uidClick"):
            src = self.function(fn)
            self.assertNotIn("mousedown", src)
            self.assertNotIn("left_click_drag", src)
            self.assertNotIn("resize", src)

    def test_plain_clicks_still_reach_the_sitting(self):
        """Inspecting a state you must click into requires the sitting to keep working."""
        click = self.function("uidClick")
        self.assertIn("if(!UID.on || !e.altKey) return;", click)

    def test_token_values_are_set_as_custom_properties_only(self):
        apply_ = self.function("applyUiTokens")
        self.assertIn("root.style.setProperty(name", apply_)
        self.assertIn("/^--[a-z][a-z0-9-]*$/.test(name)", apply_)
        # never a stylesheet insertion, which would accept arbitrary declarations
        self.assertNotIn("insertRule", apply_)
        self.assertNotIn("innerHTML", apply_)

    def test_copy_is_painted_as_text_not_markup(self):
        """A catalog string is data. Rendering it as HTML would make copy a script sink."""
        apply_ = self.function("applyUiCopy")
        self.assertIn("el.textContent = v", apply_)
        self.assertNotIn("innerHTML", apply_)
        badge = self.function("uidRenderBadge")
        self.assertIn("textContent", badge)

    def test_wrapper_elements_are_skipped_not_blanked(self):
        """textContent on a tagged wrapper would delete its children."""
        apply_ = self.function("applyUiCopy")
        self.assertIn("if(el.children.length)", apply_)
        self.assertIn("UIC_SKIPPED.push", apply_)

    def test_copy_lands_even_if_init_fails(self):
        """init() can die on a bad project; the sitting must still read correctly."""
        self.assertIn("applyUiCopy();\napplyUiTokens();", self.html)

    def test_the_inspector_offers_a_pasteable_reference(self):
        """The point of the overlay: a line that names the key and the file."""
        badge = self.function("uidRenderBadge")
        self.assertIn("UID.ref = 'kettle ui: '", badge)
        self.assertIn("file=", badge)


class NotThis(unittest.TestCase):
    """The fourth response: set a file aside with one click, bring it back with another."""

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_the_control_sits_in_the_ritual_row(self):
        row = self.html[self.html.index('id="ritual"'):self.html.index('id="commentpanel"')]
        self.assertLess(row.index('id="comment"'), row.index('id="notthis"'))
        self.assertLess(row.index('id="notthis"'), row.index('id="sweepbtn"'))
        self.assertIn("$('notthis').onclick = setAside;", self.html)

    def test_a_set_aside_file_counts_as_handled(self):
        """Otherwise one set-aside file would block auto-sweep forever."""
        handled = function_source(self.html, "isHandled")
        self.assertIn("'set-aside'", handled)
        self.assertIn("!isHandled(e)", function_source(self.html, "maybeAutoSweep"))

    def test_proposal_cannot_be_set_aside(self):
        self.assertIn("isProposalEntry(cur)", function_source(self.html, "notThisMark"))
        self.assertIn("isProposalEntry(cur)", function_source(self.html, "setAside"))

    def test_labels_come_from_the_catalog(self):
        mark = function_source(self.html, "notThisMark")
        self.assertIn("uic('notThisLabel'", mark)
        self.assertIn("uic('notThisUndoLabel'", mark)
        # and Comment no longer overwrites its own catalog label
        self.assertIn("uic('commentLabel', 'Comment')", function_source(self.html, "commentMark"))


class FinishBatchAndAgentsTab(unittest.TestCase):
    """The words a user meets in the ritual row and in settings (2026-10-06)."""

    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_the_close_button_is_finish_batch_everywhere_it_relabels(self):
        self.assertIn('data-uic="sweepLabel" data-uic-title="sweepHint">Finish batch</button>', self.html)
        src = function_source(self.html, "sweepClicked")
        self.assertNotIn("'Sweep'", src)
        self.assertIn("uic('sweepUndoLabel', 'Undo')", src)

    def test_the_kit_editor_lives_in_the_agents_tab(self):
        self.assertNotIn('data-tab="curators"', self.html)
        self.assertIn('<div class="asec" data-tab="agents" id="kitsec">', self.html)
        self.assertIn("const ADMIN_TABS = ['appearance','behavior','agents','projects','diagnostics'];",
                      self.html)

    def test_a_saved_curators_tab_opens_agents(self):
        self.assertIn("if(name === 'curators') name = 'agents';",
                      function_source(self.html, "setAdminTab"))


class FrontendSyntaxGate(unittest.TestCase):

    def test_index_html_has_inline_scripts(self):
        blocks = inline_scripts(INDEX.read_text(encoding="utf-8"))
        # The boot bootstrap + the main script are both inline; guard against a
        # regex that silently matches nothing (which would make the gate a no-op).
        self.assertGreaterEqual(len(blocks), 2, "expected inline <script> blocks")

    def test_inline_scripts_parse(self):
        html = INDEX.read_text(encoding="utf-8")
        for idx, source in inline_scripts(html):
            with self.subTest(script=idx):
                proc = node_check(source)
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"inline <script> #{idx} in index.html failed node --check:\n"
                    f"{proc.stderr}",
                )

    def test_static_js_files_parse(self):
        js_files = sorted(STATIC.glob("*.js"))
        self.assertTrue(js_files, "expected at least one .js file under static/")
        for path in js_files:
            with self.subTest(js=path.name):
                proc = subprocess.run(
                    [NODE, "--check", str(path)], capture_output=True, text=True
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"{path.name} failed node --check:\n{proc.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
