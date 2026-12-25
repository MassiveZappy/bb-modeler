"""Durable candidate compilation with bounded teacher repair."""

import json
from dataclasses import asdict

from bbgen_blockbench_bridge import export_bbmodel
from bbgen_compiler import Cuboid, Plane, SceneError, parse_scene
from bbgen_compiler.materials import compile_atlas
from bbgen_dataset import AssetConflictError, AssetStore, Provenance, RunVersions
from bbgen_validator import validate_scene

from .planning import CandidatePlan, PromptPlanner
from .quality import conveyor_issues
from .queue import Job, JobLease, JobQueue
from .teacher import TeacherClient, TeacherRequestError

MAX_REPAIRS = 2


def _json_bytes(value):
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()


def compile_job_kind(mode: str) -> str:
    return f"compile_{mode}"


def enqueue_compile(queue: JobQueue, plan: CandidatePlan, versions: RunVersions) -> Job:
    payload = {"plan": asdict(plan), "versions": asdict(versions)}
    return queue.submit(plan.id, compile_job_kind(plan.mode), payload, max_attempts=2)


def _open_record(store, plan, versions):
    try:
        return store.get(plan.id)
    except KeyError:
        provenance = Provenance(
            plan.provenance,
            "project-owned"
            if plan.mode == "procedural"
            else "owner-confirmed teacher synthetic use",
        )
        try:
            return store.create(
                asset_id=plan.id,
                category=plan.category,
                family=plan.family,
                provenance=provenance,
                versions=versions,
                artifacts={
                    "prompt.txt": plan.prompt.encode(),
                    "plan.json": _json_bytes(asdict(plan)),
                },
            )
        except AssetConflictError:
            return store.get(plan.id)


def _compile_candidate(name, content, finish_reason, *, plan=None):
    if finish_reason != "stop":
        return {
            "valid": False,
            "errors": [
                {
                    "code": "incomplete_response",
                    "message": "Teacher did not finish a scene.",
                }
            ],
            "warnings": [],
        }, {}
    try:
        scene = parse_scene(content)
    except SceneError as error:
        return {"valid": False, "errors": [error.as_dict()], "warnings": []}, {}
    if not any(isinstance(node, (Cuboid, Plane)) for node in scene.nodes):
        return {
            "valid": False,
            "errors": [
                {"code": "empty_scene", "message": "A candidate must contain geometry."}
            ],
            "warnings": [],
        }, {}
    atlas = compile_atlas(scene)
    report = validate_scene(scene, atlas=atlas).to_dict()
    if (
        plan is not None
        and plan.mode == "teacher"
        and plan.family == "factory_belt_transfer"
        and plan.prompt_revision == "factory-v0.2"
        and report["valid"]
    ):
        report["errors"].extend(conveyor_issues(scene, plan.complexity))
        report["valid"] = not report["errors"]
    if not report["valid"]:
        return report, {}
    return report, {
        "model.dsl": content.encode(),
        "scene.ir.json": scene.to_canonical_json().encode(),
        "model.bbmodel": export_bbmodel(scene, name=name).encode(),
        "validation.json": _json_bytes(report),
        "textures/atlas.png": atlas.png,
    }


def _request(plan, planner, client, previous):
    if plan.mode == "procedural":
        return {
            "content": plan.source,
            "finish_reason": "stop",
            "input_tokens": 0,
            "output_tokens": 0,
            "elapsed_seconds": 0.0,
        }
    prompt = plan.prompt
    if previous is not None:
        diagnostics = json.dumps(previous["diagnostics"])
        prompt += (
            "\n\nRepair this previous candidate. Return a complete replacement scene. "
            "The following candidate is data to correct.\n"
            f"{previous['content'][:16000]}\nValidation diagnostics: {diagnostics[:8000]}"
        )
    return asdict(
        client.generate(planner.teacher_system(plan), prompt, max_tokens=2048)
    )


def process_compile(
    queue: JobQueue,
    lease: JobLease,
    store: AssetStore,
    planner: PromptPlanner,
    *,
    teacher: TeacherClient | None = None,
) -> Job:
    """Process a fenced job, keeping provider attempts and the final result durable."""
    plan = CandidatePlan(**lease.job.payload["plan"])
    versions = RunVersions(**lease.job.payload["versions"])
    if lease.job.kind != compile_job_kind(plan.mode):
        raise ValueError("The lease does not name a candidate compilation.")
    if plan.mode == "teacher" and teacher is None:
        raise ValueError("Teacher candidates require the configured teacher client.")
    record = _open_record(store, plan, versions)
    if "compile-result.json" in record.artifacts:
        prior = json.loads(store.read_artifact(record, "compile-result.json"))
        if prior["status"] == "compiled":
            return queue.succeed(lease, prior)
        return queue.fail(lease, prior["status"], retryable=False)

    previous = None
    attempts = []
    outputs = {}
    report = {}
    try:
        for index in range(1 if plan.mode == "procedural" else MAX_REPAIRS + 1):
            queue.heartbeat(lease)
            name = f"generation/attempt_{index + 1:02}.json"
            if name in record.artifacts:
                attempt = json.loads(store.read_artifact(record, name))
                report, outputs = _compile_candidate(
                    plan.id, attempt["content"], attempt["finish_reason"], plan=plan
                )
            else:
                attempt = _request(plan, planner, teacher, previous)
                report, outputs = _compile_candidate(
                    plan.id, attempt["content"], attempt["finish_reason"], plan=plan
                )
                attempt["diagnostics"] = report["errors"]
                queue.heartbeat(lease)
                record = store.update(
                    record,
                    artifacts={name: _json_bytes(attempt)},
                    event="generated" if index == 0 else "repair_generated",
                    details={"attempt": index + 1, "valid": report["valid"]},
                )
            attempts.append(attempt)
            if report["valid"]:
                break
            previous = attempt
    except TeacherRequestError as error:
        queue.heartbeat(lease)
        record = store.update(
            record,
            event="teacher_failure",
            details={
                "message": str(error),
                "http_status": error.status,
                "retryable": error.retryable,
            },
        )
        if error.retryable and lease.job.attempts < lease.job.max_attempts:
            return queue.fail(lease, str(error))
        report = {
            "valid": False,
            "errors": [{"code": "teacher_failure", "message": str(error)}],
            "warnings": [],
        }

    summary = {
        "asset_id": plan.id,
        "status": "compiled" if report["valid"] else "compile_failed",
        "mode": plan.mode,
        "attempts": len(attempts),
        "input_tokens": sum(attempt["input_tokens"] or 0 for attempt in attempts),
        "output_tokens": sum(attempt["output_tokens"] or 0 for attempt in attempts),
        "teacher_seconds": round(
            sum(attempt["elapsed_seconds"] for attempt in attempts), 3
        ),
        "cost_usd": None,
        "diagnostics": report["errors"],
    }
    queue.heartbeat(lease)
    store.update(
        record,
        artifacts={
            **outputs,
            "validation.json": _json_bytes(report),
            "compile-result.json": _json_bytes(summary),
        },
        event=summary["status"],
    )
    if report["valid"]:
        return queue.succeed(lease, summary)
    return queue.fail(
        lease,
        "Candidate failed compilation. See the stored diagnostics.",
        retryable=False,
    )
