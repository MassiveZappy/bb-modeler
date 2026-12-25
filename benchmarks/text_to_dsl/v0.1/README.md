# Initial text-to-DSL benchmark

The v0.1 manifest freezes 20 authored validation prompts across five
categories. Their families are disjoint from the curated seeds and
from the syntax trial. Keep them out of training, seed retrieval, and
synthetic prompt generation. The separate smoke prompt checks endpoint
and compiler integration. A future release evaluation requires the
sealed test families in the [benchmark protocol](../../../spec/benchmark-protocol-v0.1.md).

Use the same system prompt, case manifest, and output cap for the
original model and teacher. The runner records the model revision
provided by the operator, effective request settings, raw responses,
token usage, time, and structural validity. A regular run starts with
an excluded warm-up. Keep logs in the ignored `.local/` folder.

On Leo, the initial base runtime uses the Qwen3.5-4B Q4_K_M Ollama
artifact. Set `BASE_MODEL_DIGEST` to the digest returned by
`/api/tags` on that runtime. [Ollama model card](https://ollama.com/library/qwen3.5%3A4b-q4_K_M)

```sh
mkdir -p .local/baselines
uv run --locked python scripts/run_baseline.py --api ollama \
  --base-url http://localhost:11434 --model qwen3.5:4b-q4_K_M \
  --model-revision "$BASE_MODEL_DIGEST" --smoke --output .local/baselines/base.jsonl
```

For the teacher, set `TEACHER_BASE_URL` and `TEACHER_MODEL` and supply
the credential through `BBGEN_BASELINE_API_KEY`.

```sh
uv run --locked python scripts/run_baseline.py --api openai \
  --base-url "$TEACHER_BASE_URL" --model "$TEACHER_MODEL" \
  --smoke --output .local/baselines/teacher.jsonl
```

Omit `--smoke` for the frozen validation suite. Keep base and teacher
latency separate and review prompt fidelity before interpreting
structural validity as success.
