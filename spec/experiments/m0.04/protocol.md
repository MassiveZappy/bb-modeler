# M0.04 syntax comparison

Compare two text encodings of the same M0.03 scene. Both expose stable IDs,
group parent references, and the same default values. The samples describe an
original hinged instrument case with a planar label. The server should receive
only the selected encoding's instructions and example for each request.

## Candidate A · JSON records

Emit one JSON object with `materials` and `nodes` arrays. Material entries
use `id` and `color`. Node entries use `id` and `kind`. The kinds are
`group`, `cuboid`, and `plane`. Shapes require `size` with three
components for a cuboid and two for a plane. Optional fields are `parent`,
`translation`, `pivot`, and `rotation_deg`. Shapes may also specify
`center` and `material`. Missing parent and material fields default to
null. Missing vectors other than size default to zero. Emit only the object.

[JSON example](case.json)

## Candidate B · Line records

Emit one space-separated record per line. A material line starts with
`material ID COLOR`. A node line starts with `group ID`, `cuboid ID`, or
`plane ID` and then zero or more `key=value` fields. Use the same field
names and defaults as candidate A. Vectors use comma-separated numbers
without brackets or spaces. Omit optional references to use null.
Emit only the records.

[Line example](case.lines)

## Trial design

Use the fixed [24-task prompt list](prompts.json) for each candidate, one
response per candidate and task. Interleave paired requests and alternate
which encoding goes first. Use the same teacher model revision and
generation controls, with temperature 0, a 2,048-token output cap, one
request at a time, and a 120-second timeout. Disable reasoning output if the
endpoint supports that control. Record the resolved settings and provider
token accounting. Cap the primary run at 48 requests with no repair or
silent retry. Keep transport failures, truncation, and missing usage as
explicit outcomes. Repeat a whole paired run only if access or a
configuration error invalidates the original run.

Review each output against the same [scene semantics](../../dsl-requirements.md).
Score lexical parse, semantic validity, and prompt fidelity separately.
For failures, record the first syntax error plus any observable semantic
error classes. Use missing required parts, shape or size mismatch,
incorrect hierarchy or transform, wrong material, and extra geometry as
fidelity error classes. A parseable scene can fail fidelity. Since
several prompts admit multiple designs, inspect the normalized records
against their requirements rather than requiring a particular layout.

Report counts and denominators for attempts, provider failures, truncation,
parseability, semantic validity, and fidelity. Report median and range of
billed output tokens for comparable completed pairs and valid pairs.
If the endpoint includes hidden reasoning in that count, disclose it and
use a pinned tokenizer to measure visible output separately before using
token efficiency to select the syntax. Count the same reference assets
in both encodings under that tokenizer if available. Keep paid usage
and byte counts distinct.

Prefer the encoding with at least two more prompt-faithful valid outputs
if its first-pass parse count is within two of the other candidate's.
Otherwise, if first-pass parse counts differ by at least two, prefer the
more parseable encoding if it keeps at least as many faithful outputs.
For comparable results (counts within one), prefer lower median visible
token count on successful pairs when the gap is at least 10%. If still
tied, prefer JSON for its standard parsing and diagnostics. If the metrics
conflict outside these cases, review paired failures and record the tradeoff
before making the decision. Treat these rules as pilot decisions, with
24 paired tasks and one teacher run per task.

## Running and checking the trial

Set `BBGEN_TEACHER_API_KEY` in the process environment. Use the configured
teacher API base URL and exact model ID. Store raw responses in the ignored
local directory. The output JSONL contains resolved settings, each raw
completion, provider usage, and the provisional structural check.

```sh
mkdir -p .local/m0.04
python spec/experiments/m0.04/run_trial.py \
  --base-url "$BBGEN_TEACHER_BASE_URL" --model "$BBGEN_TEACHER_MODEL" \
  --disable-thinking --output .local/m0.04/teacher-trial.jsonl
```

Use `--disable-thinking` when the API accepts the chat-template control.
The checker validates the two trial encodings and normalizes the supported
records for review. Determine geometric fidelity against each prompt
separately. [Second equivalent JSON asset](hinge.json) ·
[Second equivalent line asset](hinge.lines)
