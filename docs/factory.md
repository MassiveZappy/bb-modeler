# Factory jobs and GPU coordination

Keep the job database and GPU lock on one local LNX filesystem. Point every
factory worker to the same queue root. `JobQueue.submit(key, kind, payload)`
is idempotent for a given key and specification. Use a stable job key for
artifact publication as well. A worker claims a CPU or GPU job, renews its
lease while active, and records one successful result or a failed attempt.

The queue preserves pending and running states, uses exponential retry
delays, and stops retrying after the configured attempt limit. A new claim
recovers expired attempts. Stale workers cannot heartbeat or publish
a result after expiry. Application workers should resume existing asset
artifacts by their job ID when an attempt ends after writing them.

Use each claim as a context manager. GPU claims additionally hold an
OS-owned exclusive lock. A missed heartbeat cannot overlap two live GPU
holders. If a worker starts the GPU task in a child process, pass
`lease.pass_fds` to the child so the lock remains held until that GPU work
ends. Run manually scheduled training or inference under the same lock
when factory GPU workers are active.

## Teacher service

Set `BBGEN_TEACHER_BASE_URL` to the allowed OpenAI-compatible API base
including `/v1`, and `BBGEN_TEACHER_MODEL` to the exact served model ID.
Supply `BBGEN_TEACHER_API_KEY` through the process environment if needed.
Use `TeacherClient.from_env()`, then `probe()` and `generate()`. The
adapter sends serial requests with a minimum interval, caps inputs and
response bodies, and distinguishes retryable HTTP or transport failures
from malformed responses. Credentials, prompt text, and completion
bodies stay out of adapter logs. The factory controls retry budgets.

The existing teacher passed a model-listing probe and one bounded
text-to-DSL request with 38 output tokens. The returned scene passed
structural validation. Vision capability remains unverified. The
project owner confirmed the teacher terms permit synthetic dataset
creation and student training. The service exposes a model alias.

## Reproducible candidate plans

`PromptPlanner(repo).batch(count, seed, mode=...)` balances the five core
categories to within one candidate per batch. It uses fixed template
families and seeded complexity, dimension, and palette selections.
Related procedural and teacher candidates share a family. Each plan
records provenance, prompt revision, and the approved seed example
selected within its category. Retrieval reads the curated seed manifest
and DSL specification. Benchmark prompts and examples are excluded.

Use `mode="procedural"` to produce DSL directly from the five parametric
families, or `mode="teacher"` for a prompt that requests the corresponding
design. Keep the seed and revision with the candidate ID for reproducible
regeneration.

## Compile and repair

Run a bounded batch on LNX with a stable seed and an isolated state root.
Set the teacher environment variables first for teacher mode.

```sh
uv run --locked python -m bbgen_factory --state .local/factory \
  --mode teacher --seed 42 --count 20
```

Each plan has an idempotent queue key. The worker stores its prompt and run
versions before generation. It preserves every response and its
diagnostics and can make up to two repair requests. Transport retries
reuse previously stored completions. Successful jobs store the DSL,
canonical IR, editable project, atlas, and validation report. Failed
candidates keep their attempts with the terminal diagnostics. The batch
reports token counts and request time, with dollar cost left unset when
the service supplies none.

## Render and submit for review

Save the compilation batch JSON and pass it to the preview worker.

```sh
uv run --locked python -m bbgen_factory.preview --state .local/factory \
  --compiled-batch .local/compile-results.json --backend cpu
```

The worker renders six named PNG views, records coverage and render
metadata, and publishes one complete pending-review version only after
all files are ready. CPU rendering can proceed while a GPU lease is held.
Choose the GPU backend only with the optional EGL dependencies installed.
Optional teacher vision critique remains disabled until verified.

## Human review dashboard

Start the loopback service from the LNX checkout. Point it at the
candidate asset store created by the factory worker.

```sh
uv run --locked python -m bbgen_reviewer --assets .local/factory/assets --port 8788
```

From DEV, forward the dashboard port before opening
[the local review queue](http://127.0.0.1:8788).

```sh
ssh -N -L 127.0.0.1:8788:127.0.0.1:8788 lemmon@100.91.234.112
```

Filter by category and status, inspect the six previews or download the
editable project, and use the comparison selector for a side-by-side
view. A, R, and E select accept, reject, and request repair respectively.
Only Save decision submits the form. Acceptance requires six rubric
scores. Rejection and repair require a reason. The saved review records
the reviewer, scores, decision, timestamp, and asset revision. An older
form cannot replace a newer review.

## Pilot calibration

Summarize the exact compilation batch after human review.

```sh
uv run --locked python scripts/summarize_pilot.py \
  --assets .local/factory/assets --compiled-batch .local/compile-results.json
```

The report counts pending, accepted, rejected, and repair-requested
versions by category. Acceptance uses reviewed decisions as the
denominator and stays unset until the first review. It retains rubric
score counts and comments for calibration. Keep raw feedback reports in
the local state directory.
