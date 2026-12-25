"""Generate a bounded, blinded comparison of targeted teacher repairs."""

import argparse
import json
import random
from dataclasses import asdict
from pathlib import Path

from bbgen_compiler import parse_scene
from bbgen_factory.generation import _compile_candidate
from bbgen_factory.planning import PromptPlanner
from bbgen_factory.teacher import TeacherClient, TeacherRequestError
from bbgen_renderer.batch import render_views

ROOT = Path(__file__).resolve().parents[1]
SEED = 9209
VIEWS = ("front", "right", "three-quarter")
RECIPES = {
    "creatures": (
        "Center the shell on the body and slightly overlap adjacent plates. The lowest shell "
        "plate should cover nearly all the back. Keep left and right legs in matched pairs, with "
        "each leg touching the body. Place two forward antennae attached to the head, with tips "
        "attached to the antennae and eyes attached to the head."
    ),
    "mechanical_vehicles": (
        "Build one continuous dark belt along the whole conveyor, with each cross slat directly "
        "touching its top surface. Mount a separate motor outside one side rail near the end "
        "roller. Show a short drive shaft joining the side motor to that roller. Use muted steel "
        "tones on rails and supports, with accent color confined to small details."
    ),
}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def generate(client, system, prompt, path, images=()):
    path.mkdir()
    try:
        answer = client.generate(system, prompt, images=images)
    except TeacherRequestError as error:
        write_json(path / "error.json", {"message": str(error), "status": error.status})
        return "Request failed"
    write_json(path / "response.json", asdict(answer))
    report, _ = _compile_candidate("trial", answer.content, answer.finish_reason)
    write_json(path / "validation.json", report)
    if not report["valid"]:
        return "Invalid scene"
    render_views(
        parse_scene(answer.content),
        path / "views",
        source_name="trial.scene",
        size=(192, 192),
    )
    return "Rendered"


def run(output):
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    client = TeacherClient.from_env()
    print(client.probe(), flush=True)
    planner = PromptPlanner(ROOT)
    rng = random.SystemRandom()
    plans = [p for p in planner.batch(15, SEED) if p.category in RECIPES]
    left_arms = ["text", "vision"] * 3
    rng.shuffle(left_arms)
    for index, plan in enumerate(plans, 1):
        pair = output / f"pair-{index:02}"
        pair.mkdir()
        prompt = f"{plan.prompt}\n{RECIPES[plan.category]}"
        system = planner.teacher_system(plan)
        original = generate(client, system, prompt, pair / "original")
        if original != "Rendered":
            write_json(pair / "excluded.json", {"reason": original})
            print(pair.name, "excluded", original, flush=True)
            continue
        source = json.loads((pair / "original/response.json").read_text())["content"]
        repair_prompt = (
            f"{prompt}\n\nReview this candidate against the requirements above. Correct any defects you "
            "find, preserve working details, and return one complete DSL scene. The views, when attached, "
            "are front, right, and three-quarter in that order.\n\nCandidate DSL:\n"
            + source
        )
        images = tuple(
            (pair / "original/views" / f"{view}.png").read_bytes() for view in VIEWS
        )
        left = left_arms[index - 1]
        mapping = {"a": left, "b": "vision" if left == "text" else "text"}
        outcomes = {}
        for label in ("a", "b") if index % 2 else ("b", "a"):
            outcomes[label] = generate(
                client,
                system,
                repair_prompt,
                pair / label,
                images if mapping[label] == "vision" else (),
            )
        write_json(pair / "assignment.json", mapping)
        write_json(
            pair / "comparison.json",
            {"category": plan.category, "prompt": prompt, "outcomes": outcomes},
        )
        print(pair.name, outcomes, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
