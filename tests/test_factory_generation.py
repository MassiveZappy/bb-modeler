import json
from pathlib import Path

from bbgen_dataset import AssetState, AssetStore, RunVersions
from bbgen_factory.generation import compile_job_kind, enqueue_compile, process_compile
from bbgen_factory.planning import PromptPlanner
from bbgen_factory.queue import JobQueue
from bbgen_factory.teacher import TeacherAnswer

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = RunVersions("commit", "0.1", "0.1", "factory-v0.1", "preview-v0.1")
VALID = "scene 0.1\ncuboid product size=2,2,2 center=0,1,0\n"


class FakeTeacher:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.prompts = []

    def generate(self, system, user, *, max_tokens):
        assert max_tokens == 2048
        assert "Approved syntax example" in system
        self.prompts.append(user)
        return TeacherAnswer(next(self.answers), "teacher", "stop", 0.012, 4, 8)


def run(tmp_path, teacher, mode="teacher"):
    planner = PromptPlanner(ROOT)
    queue = JobQueue(tmp_path / "queue")
    store = AssetStore(tmp_path / "assets")
    plan = planner.batch(1, 115, mode=mode)[0]
    job = enqueue_compile(queue, plan, VERSIONS)
    with queue.claim("test", kind=compile_job_kind(mode)) as lease:
        result = process_compile(queue, lease, store, planner, teacher=teacher)
    assert result.id == job.id
    return result, store, plan


def test_repair_passes_structured_diagnostics_and_stores_both_attempts(tmp_path):
    teacher = FakeTeacher(["scene 0.1\nplane bad size=1,0", VALID])
    result, store, plan = run(tmp_path, teacher)
    assert result.state == "succeeded"
    assert result.result["attempts"] == 2
    assert result.result["output_tokens"] == 16
    assert "size_range" in teacher.prompts[1]
    asset = store.get(plan.id)
    assert asset.state is AssetState.DRAFT
    assert store.read_artifact(asset, "model.dsl") == VALID.encode()
    assert "textures/atlas.png" in asset.artifacts
    first = json.loads(store.read_artifact(asset, "generation/attempt_01.json"))
    assert first["diagnostics"][0]["code"] == "size_range"


def test_unrepairable_output_exhausts_the_cap_and_stays_in_the_audit(tmp_path):
    teacher = FakeTeacher(["bad"] * 3)
    result, store, plan = run(tmp_path, teacher)
    assert result.state == "failed"
    assert len(teacher.prompts) == 3
    asset = store.get(plan.id)
    assert "model.bbmodel" not in asset.artifacts
    assert (
        json.loads(store.read_artifact(asset, "compile-result.json"))["status"]
        == "compile_failed"
    )


def test_procedural_plan_uses_the_same_compile_stage_without_a_teacher(tmp_path):
    result, store, plan = run(tmp_path, None, mode="procedural")
    assert result.state == "succeeded"
    assert result.result["output_tokens"] == 0
    assert store.read_artifact(store.get(plan.id), "model.dsl") == plan.source.encode()


def test_conveyor_recipe_requires_continuous_belt_and_slat_contact():
    from bbgen_factory.generation import _compile_candidate

    planner = PromptPlanner(ROOT)
    plan = next(p for p in planner.batch(5, 115) if p.family == "factory_belt_transfer")
    slats = [
        f"cuboid slat_{i} size=2,0.2,0.25 center=0,1.1,{i - 2}"
        for i in range(1, plan.complexity + 1)
    ]
    source = "\n".join(["scene 0.1", "cuboid belt size=3,1,10 center=0,0.5,0", *slats])
    report, _ = _compile_candidate(plan.id, source, "stop", plan=plan)
    assert report["valid"]
    floating, output = _compile_candidate(
        plan.id, source.replace("center=0,1.1,", "center=0,1.2,", 1), "stop", plan=plan
    )
    assert [issue["code"] for issue in floating["errors"]] == ["slat_belt_contact"]
    assert output == {}
    missing, _ = _compile_candidate(
        plan.id, "scene 0.1\n" + "\n".join(slats), "stop", plan=plan
    )
    assert missing["errors"][0]["code"] == "conveyor_parts"
