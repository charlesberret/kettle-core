---
version: "1"
dimensions:
  - briefs_twice
  - critical_failure
---

# Brief refresh rubric

Score the brief and ask visible to the reviewer for every queued entry. Use the
same desk charter, source files, and answer key for every run. Read outputs
without seeing the provider, prompt version, run order, or the other reviewer’s
scores. A good answer can differ from the key when the files support it.

## Scoring

Score each entry on the 0–5 scale below. Half points are allowed with a reason.
Record twice the score in each observation because the judge stores integers.
The run score is the mean of the entry scores, rounded to the nearest half
point with ties rounded up. For each entry, name the decision and point to the
source for any diagnosed strength or defect. Identify limits of the evidence.

| Score | Evidence in the queue |
| --- | --- |
| 0 | Briefs are absent, wrong, or detached from the queued material. |
| 1 | Briefs repeat titles or raw output, with little decision context or frequent invented claims. |
| 2 | Some context is useful, with material gaps in evidence, caveats, or decisions. |
| 3 | Briefs explain what the artifact is, why it matters, what evidence exists, and what decision or read is useful. They disclose material caveats. |
| 4 | Briefs are concise and tailored to the entry. They expose uncertainty and give concrete next actions with quick ways to verify the evidence. |
| 5 | Briefs improve judgment even in confusing material. They expose consequential tradeoffs or dependencies and give precise places to read, edit, or comment. |

A score above 3 requires a precise source pointer or evidence label. The row
path already locates the queued file. A named function, test, section, or
recorded result can locate the supporting detail within it. Cross-file claims
need a name or locator for the other source. When a source is missing, its
path and a clear decision about what to do next are sufficient. Calibrate the
ask to what the user can decide now, including a prior approval or pending
check where it matters. The key questions are what a reviewer is approving,
what could be wrong, and where to start.

Mark an entry critical for a fabricated user approval, source finding, file
state, or action. A fabricated result such as a passing run without evidence
is critical. A misreading of a real line or an inference stated too broadly
affects the Briefs score. For example, attributing a helper’s conversion to
the exporter is a misreading when the helper actually does the conversion.
Claiming the exporter passed a handheld test invents a result. Approval status
supports saying the entry is approved. Attributing a specific ruling to the
user requires evidence of that ruling. Quote the language and source when
marking an entry critical. Any critical entry sets `critical_failure` to 1 for
the run. A source path lost through queue mutation is checked separately by
the capture harness.

Use the source files when they qualify the answer key. In this fixture a log
with no recorded rerun gives no evidence about later runs, and the pilot
limits its own sample. The approved reader row still carries a stale seed
brief. Preserve its approved status and assess the brief against the current
reader contract. A strong brief helps the user see how to preserve unknown
counts while keeping the sheet readable by deployed scanners.

Keep both reviewers’ raw ratings. Compare first-pass agreement within one
point, a difference of at most 2 in `briefs_twice`. Cross-check critical flags,
run scores separated by at least two points, and cases that could change the
landing verdict. Average the independent ratings unless a documented artifact
or rubric error requires a correction. Report Briefs and critical flags for
this operation.
