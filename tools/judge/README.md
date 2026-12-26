# Sitting judge

Versioned rubrics and headless scenario runs. The judge does not call a model
and does not read an API key. A runner command scores one scenario and prints JSON.

```sh
python -m tools.judge run \
  --rubric sitting \
  --scenarios founding-interview \
  --runner 'python my_runner.py {scenario}' \
  --parallel 4 \
  --out scores.json

python -m tools.judge verify scores.json --rubric sitting
```

## Rubric

`rubrics/<name>.md` opens with front matter (`version`, and `dimensions` in
score order). The hash covers the dimension list and the body after the
closing `---`: SHA-256 over `dimensions: ` plus the dimensions joined by commas
and a newline, followed by the normalised body.

Body normalisation:

- newlines become `\n`
- trailing whitespace is stripped on each line
- blank lines at the start and end of the body are dropped
- the hashed text ends with one newline

`version` is stored on every row and is not part of the hash. Edit the body or
add, drop, or reorder a dimension and `verify` rejects scores recorded under
the old hash.

`rubrics/sitting.md` is a template. It is full of `TODO(patron)` markers.

## Scenarios

`scenarios/<name>.yaml` is a list of scenarios. Each one has an `id` and a
`fixture` directory. `scenarios/template.yaml` is the placeholder.
`scenarios/founding-interview.yaml` is the founding set (empty folder, notes,
interrupted founding, re-found, and the other `kettle found` outcomes). The
fixtures are synthetic.

## Runner

`{scenario}` in `--runner` is replaced with the scenario id (after the command
is split, so the id stays one argument). The process starts in `tools/judge`.
Stdin is a JSON object with the scenario, the fixture path, and the rubric hash.
The environment also carries `JUDGE_SCENARIO`, `JUDGE_FIXTURE`, `JUDGE_RUBRIC`,
`JUDGE_RUBRIC_VERSION`, and `JUDGE_RUBRIC_SHA256`.

Stdout is one JSON object:

```json
{"scores": {"founding_sentence": 1}, "notes": "short prose"}
```

Score values are integers. When the rubric lists dimensions, every score name
must be one of them. A non-zero exit, a timeout, or stdout that is not
that object becomes an `error` row. The other scenarios still run. Rows are
written in scenario-file order, so `--parallel 4` matches `--parallel 1`.

Each row records `runner`, the `--runner` template as given (with
`{scenario}` unexpanded). `run_id` is the first 16 hex characters of SHA-256
over `rubric_sha256`, a newline, the scenario id, a newline, and `runner`, so
the same scenario scored by a different runner gets a different `run_id`.
Identical inputs write byte-identical `scores.json`.

## Verify

`verify` loads `schemas/scores.schema.json`, recomputes the rubric hash, and
fails when any row was recorded under a different body.

## Compare curator brief refreshes

Run Kettle's `refresh-briefs` command on the disposable stockroom desk through
your authenticated provider CLI. Each capture starts with a fresh registry,
desk, and provider session. Use a new output directory for each turn.

```sh
python -m tools.judge.brief_refresh --provider claude --model sonnet --out review/baseline
python -m tools.judge.brief_refresh --provider claude --model sonnet \
  --template path/to/candidate-refresh-briefs.md --out review/candidate
```

Use `--provider chatgpt --model <codex-model> --effort high` for the Codex CLI.
For a compatible custom agent, use `--provider cli --command <executable>`
with a model ID or `--model default` to let the agent choose.
Use the same provider and model, effort, and local setup for matched turns.
`--template` substitutes a full refresh template before Kettle assembles the
prompt. The rest of the turn goes through the normal CLI and provider adapter.

`result.json` separates the Kettle exit status from evidence of a successful
provider turn and queue write. The capture checks that both fields were
refreshed on all ten rows, the queue's other data and order are preserved,
and the staged project and desk file names, bytes, and link targets are
preserved apart from the queue and Kettle session bookkeeping. Permission bits
and empty directories fall outside that file check. Keep the captured
prompts, streams, and snapshots private. Provider logs can include ambient
tool activity. The scratch desk stages the experiment while the provider's
own permissions govern other process reads and writes.

Prepare a neutral packet for independent reviewers, with the run key kept
private until both reviews are recorded.

```sh
python -m tools.judge.brief_review blind --out review/blind review/baseline review/candidate
python -m tools.judge.brief_review score --packet review/blind/packet.json \
  --ratings review/reader-a.json --out review/reader-a-scores.json
python -m tools.judge verify review/reader-a-scores.json --rubric brief-refresh
```

Give reviewers `packet.json` with the rubric, source files, and briefs. They
return one row per sample and an observation for every entry. `twice` is the
entry's 0–5 Briefs score multiplied by two. `critical` is 1 for a critical
failure and 0 otherwise. The score command derives each sample's aggregate
score and writes a standard, rubric-hashed judge file.

```json
{"ratings": [{"id": "sample-01", "notes": "Summary of the sample's strengths and gaps",
  "observations": {"export": {"twice": 6, "critical": 0, "evidence": "Names the ordering decision"}}}]}
```

The example shows one observation. Real ratings include every entry and
sample in the packet. For multiple providers, compare matched runs within
each provider before making a cross-provider quality claim.
