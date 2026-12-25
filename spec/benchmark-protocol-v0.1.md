# Text-to-DSL benchmark protocol v0.1

This protocol governs the initial base, teacher, and student comparison.
It evaluates single-attempt text-to-DSL generation for the geometry and
solid-color scope defined in [M0.03](dsl-requirements.md). All numbers below
are evaluation settings or proposed gates.

## Case set and split isolation

Use stable IDs `case_000001` and `family_000001` assigned once by the
benchmark maintainer. Each case records a prompt, family ID, category,
difficulty tier, required features, acceptable variants, and scoring notes.
Each family groups related assets, prompts, paraphrases, and procedural
variants. Record the author, source, and license or original provenance.

Stratify by asset category and complexity. Use props and tools, furniture,
mechanical assemblies and vehicles, small structures, and creatures.
Cover asymmetric geometry, non-uniform sizes, color distinctions, planes,
and rotated or nested pivots across categories. Use simple, multi-part,
and hierarchical tiers. Include both underspecified creative requests and
precise layout constraints. Each criterion in the case record must be
observable in the editable scene or standard rendered views.

Keep one whole family in one split. Benchmark validation families can
support tuning and evaluator calibration. Sealed test families stay out
of training, retrieval, template creation, repair sampling, and
checkpoint selection. Record procedural lineage and inspect near-duplicates
across splits before freezing a release. Treat the public M0.04 syntax
prompts and authored examples as development material. If test results
guide tuning, seal a new test release before making a final claim.

Freeze each release with the exact case manifest, selection seed, family
assignments, and provenance. Freeze at least 100 paired test cases for an
M4 release comparison, stratified across the five categories. Use the same
cases and scoring rules for every candidate in a release.

## Before the run

Record Git commit, DSL and IR versions, prompt revision, dataset and case
manifest revisions, model and tokenizer revisions, adapter/checkpoint IDs,
quantization, inference runtime, generation settings, validator revision,
and renderer configuration. Keep the case manifest and response records
durably associated with that tuple.

Run the original untrained base first on the frozen tasks. Use one shared
prompt template containing the same instructions and allowed development
examples for base, teacher, and student. Apply each model's native chat
template and record it. Use temperature 0, a 4,096 generated-token cap
and a 120-second wall-clock limit per first attempt as initial settings.
Fix these settings for a comparison. If a provider lacks a setting, disclose
the difference and record its actual value. Use the same stop policy and
disable repair, external tools, and retrieval for all candidates in the
primary track. A later repair track must identify the first result separately.

Measure from submission to complete response. Use a fixed concurrency of
one and run one excluded warm-up per model. Report cold start separately
if measured. Record inference location, GPU model, runtime, and peak GPU
memory where accessible. Use the same RTX 3060 for base and student when
supported. Report remote teacher timing separately from local deployment
comparisons.

## Automated and blind review

Compile and validate the raw response with the same compiler revision and
diagnostic rules. Record timeout, transport failure, truncation, parse
failure, validation failure, or success for every attempt. First-pass
validity is successful compile and validation divided by all submitted
cases. Record prompt-constraint checks when an exact assertion is available.
Keep manual fidelity scoring for artistic or open-ended requirements.

Use identical camera angles, framing policy, lighting, backgrounds, and
pixel filtering for blind renders. Label each pair anonymously, randomize
left and right with a recorded seed, and rotate reviewing order. Show the
prompt alongside consistent front, side, and three-quarter views. Permit
inspection of the editable hierarchy under anonymous labels. Use at least
two independent reviewers per pair for release scoring. A third reviewer
resolves disagreement when necessary. Preserve the original votes and
report agreement. Use anonymous candidate identifiers until scores are frozen.

Score each dimension from 0 to 4. A score of 0 indicates an absent or
unusable result for that dimension. A score of 2 indicates partial success
with a visible shortcoming. A score of 4 indicates that the asset fulfills
the criterion. Use 1 and 3 for intermediate results.

| Dimension | Weight | What to inspect |
| --- | --- | --- |
| Prompt fidelity | 25 | Required parts, counts, placement, color, and requested pose |
| Silhouette and proportions | 25 | Readability at the standard views, coherent scale |
| Palette | 20 | Intentional contrast, color placement, readability in flat-color scope |
| Geometric craft | 15 | Primitive use, purposeful overlaps, clean silhouettes and joints |
| Editability | 10 | Meaningful groups, pivots, and separable parts |
| Style | 5 | Cohesion with the requested stylized pixel-art direction |

Collect the weighted score and a separate paired preference of left, right,
or tie. Count a valid output against an invalid output as a win for the
valid output in the overall pairing. Count two invalid outputs as a tie.
Report valid-versus-valid human preference separately. A complete-case
artistic comparison alone can mask compilation failures.

## Reporting and proposed gate

Report attempts, compile and validation counts, hard failures by class,
component scores, per-category scores, preferences and ties, and
representative failure cases. Report token use, completion time, timeout
rate, and available VRAM measurements by model. Include median and p95
latency and clearly identify how timed-out attempts contributed. Compute
95% uncertainty intervals for paired differences and preferences by
resampling whole families with a recorded seed.

Propose a minimum of 95% first-pass validity and a 60% student win rate
against the base on at least 100 pairs, with ties included in the
denominator. Propose a maximum drop of 10 percentage points in prompt
success for any of the five categories with at least 20 cases. Ratify
these thresholds and the maximum acceptable interactive latency before
unblinding release results. Report the actual sample size, intervals,
per-category outcomes, and latency alongside the gate decision.
