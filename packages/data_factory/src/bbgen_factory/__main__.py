"""Run an explicitly bounded factory compilation batch."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from bbgen_dataset import AssetStore, RunVersions

from .generation import compile_job_kind, enqueue_compile, process_compile
from .planning import PROMPT_REVISION, PromptPlanner
from .queue import JobQueue
from .teacher import TeacherClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument(
        "--mode", choices=("teacher", "procedural"), default="procedural"
    )
    parser.add_argument("--budget-seconds", type=int, default=900)
    args = parser.parse_args()
    if not 1 <= args.budget_seconds <= 3600:
        parser.error("--budget-seconds must be between 1 and 3600.")
    queue = JobQueue(args.state / "queue", lease_seconds=150)
    store = AssetStore(args.state / "assets")
    planner = PromptPlanner(args.repo)
    teacher = TeacherClient.from_env() if args.mode == "teacher" else None
    plan = planner.batch(args.count, args.seed, mode=args.mode)
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=args.repo, text=True
    ).strip()
    versions = RunVersions(
        revision,
        "0.1",
        "0.1",
        PROMPT_REVISION,
        "preview-v0.1",
        teacher_model=None if teacher is None else teacher.settings.model,
    )
    jobs = [enqueue_compile(queue, item, versions) for item in plan]
    deadline = time.monotonic() + args.budget_seconds
    while time.monotonic() < deadline:
        if all(queue.get(job.id).state in {"succeeded", "failed"} for job in jobs):
            break
        lease = queue.claim("compile-cli", kind=compile_job_kind(args.mode))
        if lease is None:
            time.sleep(0.25)
            continue
        with lease:
            result = process_compile(queue, lease, store, planner, teacher=teacher)
        print(f"{result.key} {result.state}", file=sys.stderr, flush=True)
    outcomes = []
    for job in jobs:
        current = queue.get(job.id)
        summary = current.result
        if summary is None and current.state == "failed":
            try:
                record = store.get(current.key)
            except KeyError:
                record = None
            if record is not None and "compile-result.json" in record.artifacts:
                summary = json.loads(store.read_artifact(record, "compile-result.json"))
        outcomes.append(
            {
                "id": current.key,
                "state": current.state,
                "result": summary,
                "last_error": current.last_error,
            }
        )
    print(json.dumps(outcomes, indent=2))
    return int(any(outcome["state"] != "succeeded" for outcome in outcomes))


if __name__ == "__main__":
    raise SystemExit(main())
