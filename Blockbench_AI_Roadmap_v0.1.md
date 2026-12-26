# Blockbench AI — Engineering Roadmap

**Version:** 0.1 • **Date:** 2026-12-25 • **Status:** Proposed implementation plan  
**Project scope:** Specialized AI for editable, stylized 3D pixel art  
**Primary checkpoint:** `Qwen/Qwen3.5-4B` (post-trained, multimodal)  
**Teacher:** Existing Qwen4-35B access, inference only

## 1. Project objective and fixed decisions

Build a specialized local AI capable of generating, texturing, editing, rigging and eventually animating Blockbench-compatible assets. The model emits a custom domain-specific language (DSL), not raw Blockbench JSON or arbitrary meshes. A deterministic compiler produces actual assets.

- Allowed geometry: cuboids (including non-uniform dimensions), planes, arbitrary transforms, groups and pivots. No custom meshes, arbitrary vertices, sculpting or smooth-surface geometry.
- Artistic target: intentional stylized 3D pixel art, not simply voxelized generic meshes or stacks of untextured boxes.
- Pixel-art textures, UV mapping, hierarchy, bones and keyframes are part of the eventual format. Begin with geometry and basic color/material support; add richer functionality in controlled increments.
- First milestone model: text-to-DSL. Image-to-DSL, visual correction, more sophisticated textures, editing and animation follow.
- Start with the post-trained Qwen3.5-4B checkpoint, quantized LoRA supervised fine-tuning (QLoRA SFT). Freeze the vision encoder initially where applicable. Preserve a route to multimodal training later.
- No initial DSL dataset exists. Bootstrap it from curated seed examples, procedural generators, teacher-generated assets, review and correction. Use public or third-party artwork only when its license permits the intended use and retain provenance.
- Keep the DSL, dataset and evaluation model-independent. Do not train alternative student models until the primary checkpoint has a meaningful baseline.
- Primary success: a specialized student that generates attractive, technically valid, editable assets, demonstrably better than its untrained base on held-out tasks.

### Status and identifiers

A# identifies an application or subsystem; S# identifies an execution stage; M# identifies a milestone with a demonstrable exit gate; M#.## identifies a bounded implementation task. These identifiers remain stable as the roadmap changes. Checklist items without an explicit status are **not started**. Estimates and performance targets are planning assumptions, not completed or measured results.

## 2. Machines and development workflow

| ID | Machine / service | Role | Constraints |
|---|---|---|---|
| DEV | Separate MacBook (current development machine; specs unspecified) | Main IDE, Git checkout, AI-assisted coding (e.g., OpenAI Sol), unit tests, docs, Blockbench GUI checks and review dashboard | Do not assume CUDA, large RAM or long-running compute. It need not stay online. |
| LNX | Linux server: fast CPU, 32 GB DDR5 | Always-on services, data factory, compiler, CPU validation, dataset and checkpoint storage, CPU rendering fallback, orchestration | Primary compute/deployment host. Limit resource use, rotate logs, check disk capacity. |
| GPU | NVIDIA GeForce RTX 3060, 12,288 MiB VRAM, in LNX | Batch GPU rendering, local model inference, vision scoring, QLoRA and deployment | One GPU; schedule mutually exclusive GPU-heavy jobs. No model-parallel dependency on Macs. |
| TEACHER | Existing unlimited Qwen4-35B access | Teacher generation, correction, captioning and optionally visual critique | Inference only; confirm endpoint capabilities, terms for synthetic training data, concurrency and rate limits. |
| ULTRA | M3 Ultra, 96 GB | Retain existing Qwen4 model and existing service | No new training, model replacement, rendering, deployment or competing workloads. Existing Qwen calls only if that is the authorized teacher endpoint. |
| M1 | M1 Max, 32 GB | Emergency fallback only | Not used by the planned stages; explicit decision before use. |
| CLOUD | Up to $40 | Contingency for measured, otherwise unavoidable GPU constraints | No spending by default. Estimate cost and obtain approval before launching jobs. |

### DEV ↔ LNX workflow

1. Develop and test normal Python/TypeScript changes on DEV. Use a private Git remote (or another agreed repository transport), branches/commits, and lockfiles. Never commit secrets or datasets to Git.
2. Sync committed changes to LNX via Git over SSH or a configured CI deployment. The MacBook does not need to host any runtime service.
3. On LNX, use a pinned Linux/Python/CUDA environment; keep persistent jobs under a service manager (e.g., systemd) and a durable job queue. Protect APIs with private-network access and authentication where appropriate. Credentials are supplied via environment/secret files, not code.
4. Run GPU smoke tests, benchmarks and training on LNX; save data, reports and logs there. Retrieve small reports, previews and test outputs to DEV for inspection. Keep bulky datasets/checkpoints on LNX with backup policy.
5. Preserve an explicit version tuple with every run: Git commit, DSL/IR schema, prompt revision, teacher/student model revision, dataset manifest, training configuration and render configuration.
6. Use the GPU lease/scheduler to coordinate workloads. CPU orchestration, validation, teacher calls and CPU rendering can proceed while GPU training runs; GPU render/critic/inference work must wait for a lease. Preempt training only at durable checkpoints.

## 3. Applications (A#)

| ID | Application | Main responsibilities | Dependencies | Runtime |
|---|---|---|---|---|
| A1 | DSL & compiler | Grammar, typed intermediate representation (IR), semantics, constraints, macros, deterministic compilation, diagnostics, texture/rig/animation extensions and constrained decoding grammar | None | DEV, LNX CPU |
| A2 | Blockbench bridge | Export valid .bbmodel + textures, import supported projects, normalize coordinate/UV systems, preserve semantics and round-trip; explicitly reject unsupported meshes | A1 | DEV, LNX CPU |
| A3 | Headless renderer | Deterministic batch renders, orthographic/perspective cameras, nearest-neighbor pixel textures, silhouette/depth outputs and animation previews | A1 | GPU; CPU fallback; DEV smoke tests where supported |
| A4 | Asset validator | Structural, geometric, UV, hierarchy, bounds, complexity and animation checks; separate errors from warnings | A1; A2/A3 for end-to-end checks | DEV, LNX CPU |
| A5 | Synthetic data factory | Prompt sampling, retrieve docs/examples, teacher calls, compilation, correction, render requests, quotas/retries, submission, resumable queue and generation modes | A1–A4, A6, A7 review interface | LNX CPU, TEACHER; GPU jobs by lease |
| A6 | Dataset manager | Asset records, versioned manifests, deduplication, provenance, immutable accepted samples, split isolation, export for training | A1–A4 contracts | LNX CPU/storage |
| A7 | Artwork reviewer | Human dashboard, review/ranking, rendered previews, category-dependent artistic rubric, optional teacher vision and learned critic | A3, A4, A6 | DEV browser; LNX CPU; optional GPU/TEACHER |
| A8 | Model trainer | QLoRA SFT, text and later vision batches, validation/loss/VRAM logs, safe resume, checkpoint/export and optional preference training | A6, A9 protocol | GPU; LNX CPU for preprocessing |
| A9 | Benchmark suite | Fixed tasks, base/teacher/student comparison, validity, fidelity, artistic quality, latency, token use, GPU memory and reproducible reports | A1–A4; A6 for frozen splits | LNX CPU/GPU; DEV review |
| A10 | Blockbench AI copilot | Inference API/CLI, Blockbench plugin, preview/commit/undo, targeted editing, textures, rigging and optional animations | A1–A4, A8, A9 | DEV plugin development; LNX inference; user's Blockbench client |

### Engineering layout (proposed monorepo)

    spec/                      DSL, grammar, IR, conventions, decisions
    packages/compiler/         A1
    packages/blockbench_bridge/ A2
    packages/renderer/         A3
    packages/validator/        A4
    packages/data_factory/     A5
    packages/dataset_manager/   A6
    packages/reviewer/         A7
    packages/trainer/          A8
    packages/benchmark/        A9
    packages/inference/        A10 server/CLI
    plugin/blockbench/         A10 client
    examples/                  Hand-curated original seed assets
    tests/                     Fixtures, unit and integration tests
    configs/                   Versioned presets, no secrets
    scripts/                   Dev/deployment/validation helpers
    infrastructure/            Service definitions, GPU scheduling
    docs/                      Usage, runbooks, decisions, roadmap

Proposed implementation stack: Python, Lark (or a comparable deterministic parser), NumPy, Pillow, ModernGL or a compatible headless backend, SQLite, FastAPI, a minimal Svelte/React or plain-web review UI, PyTorch/Unsloth with supported Qwen3.5 training paths, TypeScript or JavaScript for Blockbench. Use GGUF/llama.cpp deployment only after verifying export and fidelity, including vision support if required. These are choices to validate in small prototypes, not hard requirements.

## 4. Execution stages (S#)

Stages may overlap but must respect the milestone gates; no long training run before a validated pipeline, dataset and benchmark exist.

| Stage | Target milestone(s) | DEV MacBook | LNX CPU | RTX 3060 | Teacher |
|---|---|---|---|---|---|
| S0 Language design | M0 | DSL/IR design, test harness and prompt experiments | Repo/environment smoke checks | Idle or brief baseline test | Compare syntax candidates and generate seed experiments |
| S1 Infrastructure | M1 | Implement/test A1–A4; verify projects in Blockbench | Compiler, exporter, validator, CPU render fallback | Renderer smoke/batch tests; optional baseline | Seed examples only |
| S2 Data bootstrap | M2 | Build review UI, inspect samples, approve rubric | A5/A6/A7 services, generation and data storage | Render and review queue | Continuous permitted generation/repair/captioning |
| S3 Initial training | M3 | Implement trainer and benchmark integration; inspect results | Dataset preparation, experiment management; factory continues | Short training smoke, then checkpointed QLoRA | Continued generation using existing service |
| S4 Evaluation and expansion | M4 | Inspect blind comparisons, identify failure classes | Deduplicate, extend balanced dataset, reports | Baseline/teacher/student evaluation, additional experiments | Target weak categories and review where available |
| S5 Advanced training | M5 | Evolve DSL safely, verify textures/rigs in Blockbench | Multimodal preprocessing, richer DSL data, queue | Image-conditioned training, richer SFT, optional preference training when justified | Generate richer assets and critiques |
| S6 Deployment | M6 | Implement and test Blockbench plugin; client setup | Authenticated inference API, queue, deployment | Quantized student inference, final benchmarks | Optional existing teacher fallback, off by default |

ULTRA remains unchanged in **every stage**; M1 and CLOUD are unscheduled contingencies only. The teacher may already be accessed through existing ULTRA inference or a separate authorized service; no additional ULTRA work is implied. Development is done from DEV rather than from LNX or either previously mentioned Mac.

## 5. Milestones and agent-sized implementation tasks (M#)

Each checklist item below is intended to be a separate bounded coding-agent task. Hand it off with this roadmap, the relevant existing files and its dependency tasks. Dependency IDs refer to required prior deliverables; dependent tasks must not be silently stubbed or claimed complete. Parallelize independent implementations only when stable interfaces have been agreed.

### M0 — Finalize the DSL specification and development foundation

**Stage:** S0 • **Applications:** A1, A9 • **Planning estimate:** 2–4 development days  
**Goal:** Decide what the model emits before investing in the dataset.

- [x] **M0.01 — Repository bootstrap.** Create the monorepo, package/test layout, Python environment lock, lint/test commands, Git ignore rules, example configuration, DEV and LNX setup guide. **Done:** clean checkout installs and runs a trivial test on DEV and LNX. **Run:** DEV + LNX CPU. **Verified:** Fresh checkouts of `182b088` passed `make setup` and `make check` on DEV (macOS arm64) and LNX (`leo`, Linux x86_64) with Python 3.12.16 and uv 0.14.0. See [setup](docs/setup.md).
- [x] **M0.02 — Resource and deployment probe.** Add a script reporting Python, CUDA, GPU memory, disk space and headless render capabilities on LNX; document SSH/Git deployment and service conventions. **Done:** real server report captured, no changes to other Macs. **Depends:** M0.01. **Run:** LNX. **Verified:** Resource and headless EGL probe run on LNX. See the [measured report](docs/reports/m0.02-leo.json) and [deployment guide](docs/lnx-deployment.md).
- [x] **M0.03 — DSL requirements and coordinate conventions.** Specify units, axes, handedness, cuboid size/center, plane definition, pivots, local/world transforms, rotation order, material/color declarations, identifiers and hierarchy. Describe texture/animation extensions and excluded geometry. **Done:** written examples resolve common ambiguity and match an explicit canonical representation. **Run:** DEV. **Complete:** [DSL requirements and coordinate conventions](spec/dsl-requirements.md).
- [x] **M0.04 — Candidate syntax evaluation.** Define 2–3 plausible syntaxes, equivalent example assets and 20–50 representative prompts; compare token counts, parseability and teacher errors using a bounded inference experiment. **Done:** comparable report and selected syntax decision. **Depends:** M0.03. **Run:** DEV/LNX + TEACHER. **Complete:** Line records selected after 20 completed teacher pairs. See the [trial report](docs/reports/m0.04-syntax.md).
- [x] **M0.05 — Grammar, IR and version contract.** Define EBNF/Lark grammar and typed scene schema, defaults, canonical serialization, diagnostics and version migration policy. Add fixtures of valid and invalid syntax. **Done:** DSL v0.1 spec and schema are reproducible and address each required primitive. **Depends:** M0.04. **Run:** DEV. **Complete:** [DSL v0.1 contract](spec/dsl-v0.1.md).
- [x] **M0.06 — Evaluation protocol design.** Define held-out task categories, blind scoring rubric, latency limits, generation settings, IDs and split policy. Establish a baseline procedure and proposed release thresholds without inventing measurements. **Done:** versioned benchmark specification. **Run:** DEV. **Complete:** [Benchmark protocol v0.1](spec/benchmark-protocol-v0.1.md).

**Gate:** DSL v0.1, canonical IR, grammar, examples, benchmark protocol, and installable repo approved. No synthetic mass generation yet.

### M1 — Working DSL-to-Blockbench asset pipeline

**Stage:** S1 • **Applications:** A1–A4, A9 • **Planning estimate:** 1–2 development weeks

- [x] **M1.01 — Parser and typed IR implementation (A1).** Parse v0.1 into source-located typed objects, validate grammar and return machine-readable diagnostics. **Done:** golden valid/invalid parser tests pass. **Depends:** M0.05. **Run:** DEV/LNX CPU. **Verified:** Golden parser and CLI-independent diagnostic tests passed on DEV and LNX.
- [x] **M1.02 — Geometry and hierarchy compiler (A1).** Implement cuboids, planes, transformations, pivots, nesting, repetition and mirroring (if included in selected grammar); canonical IDs and deterministic transforms. **Done:** numeric transform and symmetry tests plus repeatable output hashes. **Depends:** M1.01. **Run:** DEV/LNX CPU. **Verified:** Nested transforms, pivots, plane winding, bounds, and repeatable hashes on DEV and LNX.
- [x] **M1.03 — Materials and basic pixel textures (A1).** Implement palette declarations, solid colors/basic patterns and deterministic UV/atlas conventions; pixel-aligned sampling. **Done:** exact-pixel and UV fixtures, textures exported as PNG. **Depends:** M1.02. **Run:** DEV/LNX CPU. **Verified:** Exact pixels, UV bounds, and deterministic PNG output on DEV and LNX. [Compiler material API](docs/compiler.md).
- [x] **M1.04 — Blockbench exporter (A2).** Compile IR to .bbmodel, groups, pivots, faces, UVs and referenced/embedded textures for a chosen supported project format. **Done:** manually open representative exported files in Blockbench on DEV and record model/texture correctness; automated schema/fixture tests. **Depends:** M1.02–03. **Run:** DEV/LNX CPU. **Verified:** Project fixtures passed automated checks; exported geometry, hierarchy, and embedded textures inspected in Blockbench 5.2.4. [Export notes](docs/compiler.md#blockbench-export).
- [x] **M1.05 — Supported Blockbench importer (A2).** Import cuboids/planes with supported transforms, hierarchy and textures; express imported assets in canonical DSL (lossless within the supported subset). **Done:** round-trip semantic tests for geometry and texture; unsupported meshes cause clear errors. **Depends:** M1.04. **Run:** DEV/LNX CPU. **Verified:** Geometry, pivots, hierarchy, and solid atlas colors round-trip on DEV and LNX; unsupported meshes and textures are rejected. [Import scope](docs/compiler.md#blockbench-import).
- [x] **M1.06 — Headless rendering core (A3).** Implement offscreen render backend, cameras, nearest filtering, alpha, default neutral lighting and deterministic screenshots; add CPU fallback. **Done:** asymmetric color-coded fixture renders in correct orientation, GPU and fallback results inspected with documented tolerances. **Depends:** M1.02–03. **Run:** DEV + LNX GPU/CPU. **Verified:** CPU rendering on DEV, plus RTX 3060 and CPU image and depth comparison on LNX. [Renderer notes](docs/renderer.md).
- [x] **M1.07 — Batch render and diagnostic views (A3).** Add front/back/side/top/three-quarter renders, untextured mode, silhouette/depth optional outputs, size limits and CLI. **Done:** render a fixture batch headlessly with stable filenames and metadata; isolated failures do not stop the batch. **Depends:** M1.06. **Run:** LNX. **Verified:** Leo batch produced six views, depth and masks after skipping an invalid input. [Batch workflow](docs/renderer.md#batch-render-and-diagnostics).
- [x] **M1.08 — Structural and geometric validation (A4).** Implement hard errors (invalid dimensions/transforms/references/cycles/UV bounds) and soft warnings (possible floating parts, overlap, excess complexity). Support intentional overlaps and disconnected assemblies. **Done:** documented valid/invalid cases and machine-readable reports. **Depends:** M1.02–03. **Run:** DEV/LNX CPU. **Verified:** Structural errors, world bounds, UV errors, and suppressible warnings passed DEV and LNX tests. [Validation API](docs/compiler.md#scene-validation).
- [x] **M1.09 — Unified CLI and integration tests (A1–A4).** Wire compile, export, import, render, validate and inspect commands; reject excessive resources and never execute DSL as arbitrary Python. **Done:** one command builds inspectable .bbmodel and multi-view renders from a fixture; deterministic checks and end-to-end smoke test on LNX. **Depends:** M1.04–08. **Run:** DEV/LNX. **Verified:** Installed CLI built the fixture project, IR, validation report, and six render views on DEV and LNX. [Build command](README.md#build-a-scene).
- [x] **M1.10 — Curated seed set and baseline suite (A1/A9).** Author 30–50 diverse original examples (props, tools, furniture, machinery, vehicles, simple buildings, creatures), validate and visually review; implement benchmark runner and freeze a separate initial set of prompts. **Done:** files include prompts/DSL/renders, distinct benchmark held out, original model/teacher baseline callable. **Depends:** M1.09, M0.06. **Run:** DEV + LNX + TEACHER/GPU as scheduled. **Verified:** 30 validated, visually reviewed seed assets; 20 separate frozen validation prompts; both baseline endpoints passed smoke checks. [Evidence](docs/reports/m1.10-baseline-smoke.md).

**Gate:** A valid input DSL consistently produces usable editable Blockbench projects and multi-angle renders. Round-trip supported cases, seed set, validation reports and initial benchmark prompts exist. GUI correctness has been inspected on DEV.

### M2 — Autonomous synthetic data factory and initial dataset

**Stage:** S2 • **Applications:** A5–A7, A9 • **Planning estimate:** 1–2 development weeks, dataset-generation time additional

- [x] **M2.01 — Asset record schema and storage (A6).** Implement stable asset IDs, content hashes, manifest/schema, prompt, DSL, .bbmodel, texture/render files, validation/review, generation history, source/license and model versions. **Done:** atomic creation/read/update of metadata and integrity tests; accepted artifacts immutable except through new versions. **Depends:** M1.09. **Run:** DEV/LNX CPU. **Verified:** Atomic updates, stale-revision conflicts, immutable accepted versions, and digest checks passed on DEV and LNX. [Dataset storage](docs/dataset.md).
- [x] **M2.02 — Dataset index and split isolation (A6).** Build SQLite index, category filters, exact/near deduplication (scene/render fingerprints), family grouping, train/validation/test split assignments and manifest export. **Done:** duplicates flagged and related procedural variations cannot leak between splits. **Depends:** M2.01. **Run:** DEV/LNX CPU. **Verified:** Category filtering, stable manifests, exact and near-duplicate flags, and cross-split isolation passed on DEV and LNX. [Dataset index](docs/dataset.md#split-isolation-and-duplicate-checks).
- [x] **M2.03 — Durable job queue and resource lease (A5).** Implement pending/running/succeeded/failed jobs, retries, backoff, idempotent artifacts, resource classes, GPU-exclusive lease, heartbeats and recovery from worker termination. **Done:** restart test recovers without double submission; two GPU-heavy jobs cannot acquire lease simultaneously. **Depends:** M0.02, M2.01. **Run:** LNX. **Verified:** Leo restart test recovered a terminated GPU worker and published one result. [Queue and lease conventions](docs/factory.md).
- [x] **M2.04 — Teacher API adapter (A5).** Configure allowed inference endpoint, credentials from environment, request/response logs without secrets, rate limits, timeouts and capability probe (vision optional); mock API for automated tests. **Done:** tested adapter performs bounded authorized generation and handles malformed/error responses; synthetic training use confirmed before bulk generation. **Depends:** M0.01. **Run:** DEV/LNX + TEACHER. **Verified:** A bounded live teacher request passed structural validation, mock error paths passed DEV and LNX, and the project owner confirmed synthetic training use. [Teacher setup](docs/factory.md#teacher-service).
- [x] **M2.05 — Prompt and procedural generators (A5).** Build taxonomy, seeded asset prompts, complexity/style variation, template/parametric examples and provenance/family grouping; retrieval of approved DSL docs/examples. **Done:** deterministic candidate batches with balanced categories and no benchmark leakage. **Depends:** M1.10, M2.02. **Run:** LNX CPU. **Verified:** Seeded five-category batches, 50 validated procedural plans, and benchmark exclusion on DEV and LNX. [Planning conventions](docs/factory.md#reproducible-candidate-plans).
- [x] **M2.06 — Teacher generation, compile and repair loop (A5).** Request DSL, parse/validate, give structured errors, cap repair attempts and preserve failures with lineage. **Done:** 20–50 candidate jobs complete or fail cleanly, costs/latency/validity logged; no arbitrary model-generated code execution. **Depends:** M2.03–05. **Run:** LNX + TEACHER. **Verified:** 20 Leo teacher jobs passed compilation. Repairs and terminal exhaustion verified with injected failures. [Leo trial](docs/reports/m2.06-m2.07-leo.md).
- [x] **M2.07 — Render/review ingestion (A5/A7).** Dispatch CPU/GPU render jobs as available, attach results, collect automated checks and optional image critique if TEACHER supports vision. **Done:** complete candidate reaches pending-review state with all required files; CPU-only path works during GPU occupation. **Depends:** M2.06, M1.07. **Run:** LNX CPU/GPU, TEACHER optional. **Verified:** All 20 compiled assets reached pending review with six views. CPU rendering passed under a held GPU lease. [Leo trial](docs/reports/m2.06-m2.07-leo.md).
- [x] **M2.08 — Human reviewer dashboard (A7).** Implement prompt/model/renders view, side-by-side comparison, keyboard shortcuts, accept/reject/repair, rubric ratings, comments and queue filters. **Done:** records are updated safely, decisions auditable, DEV browser can review a real LNX batch. **Depends:** M2.01, M2.07. **Run:** DEV + LNX CPU. **Verified:** DEV browser opened the live Leo queue and compared real candidates; review transitions and audit records passed automated tests. [Dashboard](docs/factory.md#human-review-dashboard).
- [x] **M2.09 — Bulk factory pilot and quality calibration (A5/A6/A7).** Operate a small pilot (e.g., 100 candidates); tune prompt recipes, acceptance rubric, rejection causes and per-category quotas. **Done:** acceptance rate and human-reviewed quality recorded, weak categories and corrective actions documented. **Depends:** M2.08. **Run:** LNX/DEV + TEACHER/GPU. **Verified:** Human review accepted 11 of 20. Six blind pairs showed a syntax advantage for vision without an observed visual repair benefit. Factory v0.2 keeps text-only repair and adds targeted recipes and conveyor contact checks. [Pilot review](docs/reports/m2.09-pilot-review.md).
- [x] **M2.10 — First dataset release (A6).** Scale toward 1,000 accepted unique assets, export chat-format prompt→DSL and optional repair pairs, include provenance/licenses, split/group integrity reports, render previews and checksums. **Done:** frozen dataset manifest v1, held-out benchmark untouched, no unreviewed samples silently marked gold. If 1,000 cannot be achieved at quality threshold, report actual count and resolve data issue rather than pad it. **Depends:** M2.09. **Run:** LNX + TEACHER; DEV review. **Verified:** Leo froze and verified v1 with six deduplicated human-approved rows. This is a smoke-sized release; The subsequent reviewed geometry release v2 retained 17 examples. [Release records](docs/dataset.md#leo-v2).

**Gate:** Durable, restartable factory with reviewed, deduplicated, versioned first dataset (~1,000 accepted assets target); reproducible training export and independent held-out benchmarks. Artistic quality is not defined by compilation alone.

### M3 — First specialized Qwen3.5-4B checkpoint

**Stage:** S3 • **Applications:** A8/A9 • **Planning estimate:** 3–5 development days plus measured training compute

- [x] **M3.01 — Checkpoint and CUDA training smoke (A8).** Verify exact Qwen/Qwen3.5-4B revision, tokenizer/chat template, compatible PyTorch/Unsloth/PEFT/bitsandbytes stack. Load quantized base, attach LoRA and run tiny forward/backward/save/load test. **Done:** actual GPU memory/throughput/logs on RTX 3060, no ULTRA use. **Depends:** M0.02, M2.10. **Run:** GPU. **Verified:** RTX 3060 completed one NF4 LoRA step and adapter save/reload (412 tokens, 6,052 MiB peak reserved). [Leo report](docs/reports/m3.01-m3.02-leo.md).
- [x] **M3.02 — Training dataset loader (A8).** Validate manifests, serialize using checkpoint chat template, mask non-assistant loss, tokenize, track size/length distribution, detect oversized examples and leakage. **Done:** fixture demonstrates correct labels and EOS; no silent truncation of DSL programs. **Depends:** M2.10, M3.01. **Run:** LNX CPU. **Verified:** Leo verified all six v1 rows against the pinned chat template, exact assistant targets and EOS, checksums, and benchmark split. [Leo report](docs/reports/m3.01-m3.02-leo.md).
- [x] **M3.03 — Reproducible QLoRA training runner (A8).** Expose config, seeds, LoRA modules, rank/alpha, optimizer/schedule, gradient accumulation, checkpointing, validation, memory and tokens/sec logs; acquire GPU lease. **Done:** small real run saves/reloads adapters and resumes from checkpoint. **Depends:** M3.01–02, M2.03. **Run:** GPU. **Verified:** The resumed adapter matched the uninterrupted run byte for byte on Leo. [Report](docs/reports/m3.03-leo.md).
- [x] **M3.04 — Pilot calibration (A8).** Compare practical sequence lengths, batch/accumulation, learning rate and rank only where needed. Start at 4,096 tokens, rank 16, micro-batch 1 and gradient checkpointing; adjust based on actual OOM/throughput and task lengths. **Done:** documented feasible config, estimated full run duration based on measured training rate. **Depends:** M3.03. **Run:** GPU. **Verified:** Rank 16 and accumulation 2 processed full current-release examples on Leo, peaking at 9,470 MiB reserved. [Pilot report](docs/reports/m3.04-leo.md).
- [x] **M3.04a — Rigid rigging proof (A1–A4/A6/A9).** Define task kinds for static assets, articulated objects, and creature rigs independently of asset category. Specify resting transforms, movable groups and pose expectations. Use a radio with one independently rotating knob and an original creature with a nested limb or tail chain. Compile and round-trip the rigs, test known poses numerically, render rest and posed views, and verify both rigs by manipulating them in Blockbench. Freeze reviewed rig examples and separate held-out families before rig-inclusive training. **Depends:** M1.02, M1.04–05, M2.10. **Run:** DEV/LNX CPU. **Verified:** The project owner verified both rigs in Blockbench. Leo froze 20 approved rig rows. [Release record](docs/dataset.md#leo-rigging-v7).
- [x] **M3.05 — First full SFT run (A8).** Train on a frozen release with reviewed coverage for all three task kinds and report results per kind; log progress, validation loss, checkpoints and failures; preserve exact base/config/data identity. **Done:** usable adapter or documented blocker; selected checkpoint not chosen using test prompts. **Depends:** M3.04, M3.04a. **Run:** GPU. **Verified:** Completed one training pass over all 36 eligible rows from geometry v2 and rigging v7. The selected adapter compiled 2/10 held-out rigs versus 4/10 for the base, below the blind-review gate. [Training and comparison report](docs/reports/m3.05-v7-sft.md).
- [ ] **M3.06 — Inference/export and sanity checks (A8/A9).** Load adapter with base for inference, test generation, then investigate merged deployment quantization separately (Q4_K_M/Q6_K only when supported); compare semantic output and memory. **Done:** working inference command plus checkpoint/versioned model card; known limitations disclosed. **Depends:** M3.05. **Run:** GPU/LNX.
- [ ] **M3.07 — Initial base/teacher/student comparison (A9).** Run frozen tasks with consistent prompt, token budget, settings, independent review and report. Include first-pass validity, prompt fidelity and latency; unsupported teacher vision noted. **Done:** reproducible report on held-out prompts, examples of improvements and regressions. **Depends:** M3.06, M1.10. **Run:** GPU/TEACHER/DEV.

**Gate:** First real specialized adapter and reproducible inference, training and comparison report on the RTX 3060. Its performance need not yet exceed the base model, but any shortcoming must be documented.

### M4 — Demonstrated improvement over the base model

**Stage:** S4 • **Applications:** A5–A9 • **Planning estimate:** 1–2 development weeks; generation and training time additional

- [ ] **M4.01 — Full benchmark runner/reporting (A9).** Automate fixed train-free prompts across models/quantizations, structured render/validator output, latency/tokens/context/VRAM, blind rating tasks and report aggregation. **Done:** rerunnable reports with per-category distributions, sample counts and failure examples. **Depends:** M3.07. **Run:** LNX CPU/GPU.
- [ ] **M4.02 — Failure taxonomy and targeted prompts (A5/A9).** Analyze missing parts, poor proportions, syntax, textures, pivots and overcomplexity; add targeted generation/repair prompts without using final test examples as training. **Done:** prioritized failure report and new training-only prompt recipes. **Depends:** M4.01. **Run:** DEV/LNX + TEACHER. **Progress:** A hierarchy-focused prompt improved the student from 0/4 to 3/4 development compiles. Explicit shape instructions did not improve student compilation or resolve attachment defects. Geometry-preserving teacher edits passed six development fixtures with sampled motion checks. The dedicated local edit adapter passed 2/4 with JSON plans. [Hierarchy diagnosis](docs/reports/m4.02-rig-hierarchy-diagnosis.md) · [Geometry-first expansion](docs/reports/m4.02-geometry-first-expansion.md).
- [ ] **M4.03 — Dataset expansion and balance (A5/A6).** Scale toward 5,000–10,000 unique accepted examples, add hard cases and procedural/unrelated family diversity, keep provenance and validation/dedup/split discipline. **Done:** versioned v2 release with category distributions and duplicate/leakage audit; lower actual count if quality or throughput is limiting. **Depends:** M4.02. **Run:** LNX + TEACHER/GPU; DEV review.
- [ ] **M4.04 — Review calibration and preference records (A7).** Add randomized blind comparisons, confidence/uncertainty, review agreement tracking and chosen/rejected pairs tied to identical prompts and valid licensing. **Done:** auditable comparison set distinct from test prompts; no automatic gold labels merely from teacher confidence. **Depends:** M4.01, M2.08. **Run:** DEV/LNX.
- [ ] **M4.05 — Controlled SFT iterations (A8).** Compare v1/v2 data, selected hyperparameters or repair-data mix one factor at a time, resume safely and retain baseline checkpoints. **Done:** reproducible experiment table and best validation-selected checkpoint. **Depends:** M4.03. **Run:** GPU.
- [ ] **M4.06 — Frozen evaluation and milestone decision (A9).** Compare untrained base, teacher and candidate on independent prompts and random blind human evaluation. **Done:** candidate exceeds base by a predeclared practical margin in visual preference and/or prompt success while not regressing on valid compilation; report uncertainty and latency. Freeze a fresh sealed final test if prior results have guided tuning. **Depends:** M4.04–05. **Run:** GPU/TEACHER/DEV.

**Gate:** Measurable improvement over the original checkpoint under fair conditions. Proposed pilot targets to ratify before evaluation: ≥95% first-pass compilation and ≥60% blind preference versus untrained base on at least 100 paired tasks, with ties reported, and no major category regression. Report measured sample count and uncertainty; if not achieved, iterate within M4 before claiming success.

### M5 — Rich texturing, multimodal modeling, rigging and editing

**Stage:** S5 • **Applications:** A1–A9 • **Planning estimate:** 2–4 development weeks; training time additional  
**Scope note:** Deliver in independent feature increments; full advanced feature coverage is a goal, not a prerequisite for a geometry-only demonstration.

- [ ] **M5.01 — DSL texture language extension (A1).** Define palette, fill, rectangles/lines, dithering, transparency, layers and reusable patterns; support compact literal/run-length pixel data for compatible imported artwork where needed. **Done:** versioned grammar/IR, migration tests and exact texture fixtures. **Depends:** M4.06. **Run:** DEV/LNX CPU.
- [ ] **M5.02 — Texture compilation and round-trip (A1–A4).** Implement drawing engine, UV packing, face assignments, sampling and validated texture limits. **Done:** exported textures exactly match fixture pixels and import/export of supported texture features; visual checks in Blockbench. **Depends:** M5.01. **Run:** DEV/LNX.
- [ ] **M5.03 — Stable editing and patch operations (A1/A4/A5).** Design scoped operations on stable IDs, transactional compile/validate, preserve all unrelated parts, reject conflicts and track revisions. **Done:** tests for add/remove/move/recolor of a selected component with unaffected hashes unchanged. **Depends:** M5.01, M1.09. **Run:** DEV/LNX CPU.
- [ ] **M5.04 — Rigging and animation DSL (A1–A4).** Build on M3.04a rigid rigs and add keyframes, time units and interpolation; export supported animation data, validate and render sampled poses. No arbitrary mesh skinning. **Done:** articulated original robot/mechanical assembly animates correctly in Blockbench; fixture tests for transforms and keyframes. **Depends:** M5.03, M3.04a. **Run:** DEV/LNX CPU/GPU.
- [ ] **M5.05 — Rich task datasets (A5–A7).** Generate texture/rig/animation/editing tasks, visual reconstruction pairs using rendered assets, reference images with compatible provenance, and correction histories. **Done:** versioned manifests with diverse multi-view examples; store actual errors and corrections, protect split families. **Depends:** M5.02–04. **Run:** LNX + TEACHER/GPU; DEV review.
- [ ] **M5.06 — Vision training feasibility (A8).** Run one-image and small multi-view smoke tests with checkpoint-native processor, low resolution, frozen vision encoder and limited text context. Measure peak VRAM, image token count, loss masks and throughput. **Done:** stable feasible recipe or explicit failure report; try smaller batches/resolutions before proposing cloud. **Depends:** M5.05, M3.03. **Run:** GPU.
- [ ] **M5.07 — Multimodal/text-rich SFT (A8).** Train on controlled mixture of geometry, texture, edit/rig and image-conditioned tasks; mix earlier data to reduce regressions. **Done:** versioned checkpoint and validation report for each supported modality; preserve best geometry checkpoint. **Depends:** M5.06 (for vision), M5.05. **Run:** GPU.
- [ ] **M5.08 — Advanced evaluator (A9).** Assess texture fidelity, editing invariants, rig correctness, reference reconstruction, animation samples and geometry-only regression; separate single-view ambiguity from genuine error. **Done:** per-task reports and representative saved renders. **Depends:** M5.07 (or latest checkpoint for supported tasks). **Run:** GPU/LNX/DEV.
- [ ] **M5.09 — Optional critic and preference training research (A7/A8).** If sufficient independent human rankings exist, evaluate frozen vision embeddings + lightweight scoring head or modest DPO run; compare against human labels. **Done:** held-out quality agreement and ablation before adoption; skip with recorded reason if data/VRAM insufficient. **Depends:** M4.04, M5.08. **Run:** GPU.
- [ ] **M5.10 — Production model candidate (A8/A9).** Select checkpoint from validation results, publish a local model card specifying actual abilities, unsupported tasks, compute needs, data provenance and quantization losses. **Done:** measured final candidate artifact and repeatable inference tests; optional features not advertised unless verified. **Depends:** M5.08; M5.09 optional. **Run:** GPU/LNX.

**Gate:** Texturing, image-conditioned generation and selected editing/rig tasks demonstrated within measured resource limits; animation and critic features can be explicitly deferred if incomplete. Candidate retains prior geometry capability. Do not claim image understanding if only text training succeeded.

### M6 — Usable Blockbench copilot and deployment

**Stage:** S6 • **Applications:** A10, A1–A4, A8/A9 • **Planning estimate:** 1–2 development weeks

- [ ] **M6.01 — Local inference API and CLI (A10).** Serve pinned quantized candidate through supported runtime with generate/edit/status/cancel endpoints, schema-aware output, compiler/validation, limits and auth for nonlocal access. **Done:** clean LNX deployment and DEV CLI generation of valid asset; invalid output produces explicit error/repair path. **Depends:** M5.10 or geometry-only M4 checkpoint for early prototype. **Run:** GPU/LNX + DEV.
- [ ] **M6.02 — Inference scheduling and packaging (A10).** Integrate GPU lease, orderly model load/unload, cancellation, resource limits, service restart, configurable endpoint and logs. Prevent inference from competing with training. **Done:** restart/concurrency tests and documented startup/shutdown. **Depends:** M6.01, M2.03. **Run:** LNX GPU/CPU.
- [ ] **M6.03 — Blockbench plugin foundation (A10).** Create installable plugin with settings, prompt input, connection test, job status and generate action, loading returned project/assets without silent overwrite. **Done:** DEV Blockbench installs plugin and creates an editable asset served by LNX. **Depends:** M6.01. **Run:** DEV.
- [ ] **M6.04 — Preview, transaction and undo/redo (A10).** Show generated candidate separately, accept/reject, preserve existing project, atomic edits and undo/redo using verified Blockbench APIs. **Done:** accept/undo/redo/reject tested on existing project without data loss. **Depends:** M6.03. **Run:** DEV.
- [ ] **M6.05 — Advanced user workflows (A10).** Add selected-object edits, reference-image input, palette/texture commands, rig/animation options only when supported by candidate. **Done:** per-feature integration tests, meaningful status and fallback errors; unsupported modes disabled. **Depends:** M6.04, applicable M5 tasks. **Run:** DEV + LNX inference.
- [ ] **M6.06 — End-to-end deployment benchmark (A9/A10).** Evaluate real plugin requests, first-valid latency, export size, VRAM, cancel/restart robustness and final holdout quality; compare deployment quantization with training runtime. **Done:** benchmark report with measured performance and limitations, not aspirational token rates. **Depends:** M6.02–05. **Run:** DEV + LNX GPU.
- [ ] **M6.07 — Release and operations package (A10).** Build plugin/CLI package, installation guide, model/artifact checksums, migration and troubleshooting docs, service configuration, user data backup/restore, licenses/provenance and version changelog. **Done:** clean installation and successful generation from documented instructions; no credentials embedded. **Depends:** M6.06. **Run:** DEV + LNX.

**Gate:** Installable Blockbench plugin and CLI, verified inference from LNX, working preview/commit/undo, documented supported features and measured performance. No other machine must be dedicated beyond LNX.

## 6. Data and training principles

### Candidate lifecycle

    requested → generating → compiled → validated → rendered → pending_review
                 ↘ retryable_failure / terminal_failure
    pending_review → accepted | rejected | repair_requested
    accepted → versioned_dataset_manifest → preprocessing → training → evaluation

Keep rejected candidates only for diagnostics or explicitly curated repair/preference pairs. Teacher outputs are proposals, not inherently correct labels. Retrieve only approved examples for new teacher prompts; record prompt and DSL revisions. Generate original examples, and track licenses/terms for every non-original input/output source.

Suggested initial record:

    asset_<id>/
      metadata.json          # IDs, lineage, version tuple, family, license, state
      prompt.txt
      model.dsl
      model.bbmodel
      textures/
      renders/
      validation.json
      review.json
      generation_history.json

Do not put test assets in retrieval, synthetic generation templates, SFT or preference training. Avoid near-duplicate leakage by splitting whole semantic/procedural families. Gold reviewed data and automatically screened data should be marked separately. Human review rubrics should score prompt fidelity, silhouette/proportion, texture/palette, geometric craft, editability and style. Score weights can be adjusted after calibration (starting proposal: 25/25/20/15/10/5).

### Initial QLoRA configuration (provisional)

| Setting | Initial choice |
|---|---|
| Model | Qwen/Qwen3.5-4B, post-trained, pinned revision |
| Loading/training | 4-bit NF4/QLoRA when verified, BF16 compute if supported |
| First task | Text-to-DSL, later repair; preserve native vision capability |
| Sequence length | 4,096 tokens first; adjust for real DSL lengths and VRAM |
| LoRA rank | 16; choose supported actual target modules after smoke test |
| Micro-batch size | 1; gradient accumulation configured from measured throughput |
| Gradient checkpointing | Enabled |
| Vision encoder | Frozen initially when present; later evaluate projectors/adapters |
| Evaluation | Validation loss + visual/functional benchmark; not loss alone |
| Deployment | Adapter + compatible base initially; merge/export with verification later |

Train/serve on RTX 3060 only in the standard plan. Model/optimizer, activations, KV cache, image tokens, concurrent workloads and context length can all affect memory. Do not assume a generic QLoRA memory estimate guarantees fit. On OOM, reduce micro-batch/sequence/image size, use supported memory-saving settings or shorten examples through DSL improvements; record impact. Use the $40 reserve only after measuring the obstruction and approving the expense.

## 7. Task handoff protocol for coding LLMs

Use this template for each task, e.g., when opening a new Sol coding session:

    Task ID: M1.04
    Objective: Implement the Blockbench exporter for the existing IR.
    Read first: ROADMAP, DSL/IR specs, current source and dependency tests.
    Dependencies: M1.02/M1.03 (must exist; report if missing).
    Deliverables: Source, tests, documented commands, examples as specified.
    Constraints: DEV is primary coding machine; runtime LNX; cuboids/planes only;
                 no changes to existing Qwen service or other machines.
    Verification: Run local unit tests and targeted Linux/Blockbench checks.
    Report: Files changed, commands/results, known gaps, next dependency.
    Out of scope: Changing unrelated modules, inventing completed checks,
                  launching unapproved bulk jobs or cloud spend.

General definition of done for **every** task:

- Work is version-controlled with focused diff and documented interface.
- Unit tests and applicable integration tests pass with reproducible commands. Explicitly identify external/manual checks still pending; never claim them without evidence.
- Tests protect existing behavior and cover substantive errors/edge cases.
- Runtime machine is respected; heavy jobs are not launched from DEV or on the two reserved Macs.
- Resource ceilings, failure modes, versioning and security are considered. No secrets or huge artifacts committed.
- Update task status, dependencies and known limitations in roadmap or a linked task tracker; keep IDs stable.

Suggested task states: not started → in progress → implemented → verified → complete (or blocked/deferred). Completion requires acceptance evidence, not just source code.

## 8. Near-term launch order and risk register

Start here: **M0.01 → M0.02 and M0.03 → M0.04 → M0.05; M0.06 can proceed once the initial scope is documented.** Then M1.01. Establish the DSL and prove the renderer/exporter before investing in mass generation or a training stack.

| Risk | Mitigation / decision gate |
|---|---|
| No DSL corpus or poor teacher art | Test syntax with teacher early; curated seeds, diverse procedural examples, independent rendered/human review before scaling |
| Repetitive synthetic data | Semantic family grouping, deduplication, diversity quotas and targeted generation; prioritize quality over volume |
| Pixel textures incompatible across renderer/export | Explicit coordinate/UV convention and asymmetric pixel fixtures; actual Blockbench GUI checks on DEV |
| 12 GB VRAM insufficient for long/multimodal training | Measure smoke tests, use 4-bit and checkpointing, limit image/sequence sizes; CPU offload only after favorable measurement; cloud approval if unavoidable |
| Single GPU contention | Durable queue and exclusive GPU lease; CPU fallback, stagger training/render/inference |
| Unverified teacher terms/vision | Confirm permissions and actual endpoint modality before large requests or training on outputs |
| Dataset benchmark contamination | Freeze held-out families, exclude from retrieval/training and maintain sealed release evaluation |
| Training not better than base | M4 comparison gate, improve material/DSL/data rather than scaling blindly |
| Unstable model/runtime export | Test native adapter inference first; verify GGUF and multimodal behavior before promising deployment |
| Linux disk exhaustion or lost long runs | Capacity check, immutable manifests, resumable checkpoints, backups, retention and log rotation |
| Project grows too large | Geometry-first M1/M3 demonstration, then incremental texture/vision/rig/editing; optional critic and advanced animation deferred if necessary |

### Milestone overview

| ID | Milestone | Stage | Main exit artifact |
|---|---|---|---|
| M0 | DSL specification/foundation | S0 | Versioned grammar, IR, benchmark protocol |
| M1 | Working model pipeline | S1 | DSL→.bbmodel + validated headless renders and seeds |
| M2 | Autonomous data factory | S2 | Reviewed frozen dataset v1, ~1,000 accepted target |
| M3 | First specialized checkpoint | S3 | Qwen3.5-4B adapter + baseline comparison |
| M4 | Demonstrated improvement | S4 | Quality report, improved checkpoint, dataset v2 |
| M5 | Advanced capabilities | S5 | Rich DSL and evaluated production candidate |
| M6 | Blockbench copilot | S6 | Installable plugin, inference API and release docs |

All time estimates, sample counts and thresholds in this roadmap are proposed rather than guaranteed. No model has been trained, dataset collected, or software implemented by this roadmap alone.
