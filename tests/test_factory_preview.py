import json
from pathlib import Path

from bbgen_dataset import AssetState, AssetStore, RunVersions
from bbgen_factory.generation import compile_job_kind, enqueue_compile, process_compile
from bbgen_factory.planning import PromptPlanner
from bbgen_factory.preview import RENDER_JOB, enqueue_render, process_preview
from bbgen_factory.queue import JobQueue

ROOT = Path(__file__).resolve().parents[1]


def test_compiled_candidate_reaches_review_through_cpu_while_gpu_is_leased(tmp_path):
    queue = JobQueue(tmp_path / "queue")
    store = AssetStore(tmp_path / "assets")
    planner = PromptPlanner(ROOT)
    versions = RunVersions("commit", "0.1", "0.1", "factory-v0.1", "preview-v0.1")
    plan = planner.batch(1, 17, mode="procedural")[0]

    enqueue_compile(queue, plan, versions)
    with queue.claim("compiler", kind=compile_job_kind("procedural")) as lease:
        assert process_compile(queue, lease, store, planner).state == "succeeded"
    queue.submit("gpu-occupied", "training", {}, resource="gpu")
    render_job = enqueue_render(queue, store, plan.id, size=48)
    with queue.claim("trainer", resource="gpu"):
        with queue.claim("renderer", kind=RENDER_JOB) as lease:
            assert process_preview(queue, lease, store).state == "succeeded"
    asset = store.get(plan.id)
    assert asset.state is AssetState.PENDING_REVIEW
    assert (
        len(
            [
                name
                for name in asset.artifacts
                if name.startswith("renders/") and name.endswith(".png")
            ]
        )
        == 6
    )
    summary = json.loads(store.read_artifact(asset, "render-analysis.json"))
    assert summary["backend"] == "cpu"
    assert max(summary["foreground_fraction"].values()) > 0
    assert enqueue_render(queue, store, plan.id, size=48).id == render_job.id
    assert queue.claim("renderer", kind=RENDER_JOB) is None
