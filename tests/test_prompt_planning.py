import json
from collections import Counter
from pathlib import Path

from bbgen_factory.planning import PromptPlanner
from bbgen_validator import validate_source

ROOT = Path(__file__).resolve().parents[1]


def test_seeded_prompt_batches_balance_categories_and_exclude_benchmark_families():
    planner = PromptPlanner(ROOT)
    batch = planner.batch(23, 411)
    assert batch == planner.batch(23, 411)
    assert batch != planner.batch(23, 412)
    assert len({plan.id for plan in batch}) == len(batch)
    counts = Counter(plan.category for plan in batch)
    assert len(counts) == 5 and max(counts.values()) - min(counts.values()) <= 1

    manifest = json.loads(
        (ROOT / "benchmarks/text_to_dsl/v0.1/manifest.json").read_bytes()
    )
    family_ids = {case["family"] for case in manifest["cases"]}
    prompts = {case["prompt"] for case in manifest["cases"]}
    for plan in batch:
        assert plan.family not in family_ids
        assert plan.prompt not in prompts
        assert planner.examples[plan.seed_example]["category"] == plan.category
        system = planner.teacher_system(plan)
        assert "scene 0.1" in system and "right-handed" in system
        assert not any(prompt in system for prompt in prompts)


def test_procedural_variants_validate_and_share_semantic_families():
    planner = PromptPlanner(ROOT)
    batch = planner.batch(50, 981, mode="procedural")
    assert batch == planner.batch(50, 981, mode="procedural")
    assert len({plan.family for plan in batch}) == 5
    assert len({plan.source for plan in batch}) >= 35
    for plan in batch:
        assert plan.provenance.startswith("procedural:factory-v0.2:")
        assert validate_source(plan.source).valid
