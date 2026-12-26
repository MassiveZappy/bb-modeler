"""Prepare and score paired rig-edit generation for development fixtures."""

import argparse
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from bbgen_compiler import parse_scene
from check_rig_clearance import check
from stage_teacher_rigs import (
    ROOT,
    apply_rig_edits,
    motion_brief,
    preflight,
    source_seed,
)

JSON_SYSTEM = (
    "Return exactly one JSON object mapping each requested joint ID to a parent group, "
    "pivot coordinate and list of moved source parts. Example: "
    '{"lid_hinge":{"parent":"assembly","pivot":[0,2,-1],"parts":["lid_plate","lid_handle"]}}. '
    "Use existing source records or another requested joint as parents. "
    "Each source part belongs to at most one joint. Do not return DSL, Markdown, or explanation."
)


def trial_prompt(case, json_plan):
    if not json_plan:
        return motion_brief(case)
    user = (
        case["prompt"]
        + "\nRequested joint IDs: "
        + ", ".join(case["joints"])
        + ". Infer the parents, pivots, and moving parts.\nSource geometry: Preserve its exact rest geometry:\n"
        + source_seed(case)
    )
    return JSON_SYSTEM, user


def read_plan(case, content, *, resolve_attachments=False):
    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("The JSON plan repeats a key.")
        return result

    payload = json.loads(content, object_pairs_hook=unique_object)
    if not isinstance(payload, dict) or payload.keys() != case["joints"].keys():
        raise ValueError(
            "The JSON plan must contain all requested joint IDs exactly once."
        )
    joint_parents, pivots = {}, {}
    owners = defaultdict(set)
    for name, fields in payload.items():
        if not isinstance(fields, dict) or fields.keys() != {
            "parent",
            "pivot",
            "parts",
        }:
            raise ValueError("Each joint must include only parent, pivot and parts.")
        parent, pivot, parts = (fields[key] for key in ("parent", "pivot", "parts"))
        if (
            not isinstance(parent, str)
            or not parent.isidentifier()
            or not isinstance(pivot, list)
            or len(pivot) != 3
            or any(
                type(value) not in {int, float} or not -1e6 <= value <= 1e6
                for value in pivot
            )
            or not isinstance(parts, list)
            or any(
                not isinstance(part, str) or not part.isidentifier() for part in parts
            )
        ):
            raise ValueError("Invalid joint identifier, pivot or parts list.")
        joint_parents[name] = parent
        pivots[name] = ",".join(map(str, pivot))
        for part in parts:
            if name in owners[part]:
                raise ValueError(f"Joint {name} lists part {part} more than once.")
            owners[part].add(name)
    if resolve_attachments:
        source_nodes = {node.id: node for node in parse_scene(source_seed(case)).nodes}
        for name, parent in joint_parents.items():
            if parent in source_nodes and source_nodes[parent].kind != "group":
                candidates = owners[parent]
                if len(candidates) != 1 or name in candidates:
                    raise ValueError(
                        f"Parent attachment {parent} has no unique owning joint."
                    )
                joint_parents[name] = next(iter(candidates))

    def ancestors(name):
        seen = set()
        parent = joint_parents[name]
        while parent in joint_parents:
            if parent in seen or parent == name:
                raise ValueError("The JSON plan contains a joint cycle.")
            seen.add(parent)
            parent = joint_parents[parent]
        return seen

    lines = [
        f"group {name} parent={parent} pivot={pivots[name]}"
        for name, parent in joint_parents.items()
    ]
    for part, names in owners.items():
        if len(names) == 1:
            owner = next(iter(names))
        else:
            candidates = [name for name in names if names - {name} <= ancestors(name)]
            if not resolve_attachments or len(candidates) != 1:
                raise ValueError(f"Part {part} has conflicting joint assignments.")
            owner = candidates[0]
        lines.append(f"parent {part} {owner}")
    return "\n".join(lines)


def prepare(cases, output, *, json_plan=False):
    output.mkdir(parents=True, exist_ok=False)
    prompts = []
    for case in cases:
        system, user = trial_prompt(case, json_plan)
        prompts.append({"id": case["name"], "family": case["family"], "prompt": user})
    (output / "manifest.json").write_text(
        json.dumps({"cases": prompts}, indent=2) + "\n"
    )
    (output / "system.txt").write_text(system)


def score(cases, results, output, *, json_plan=False, resolve_attachments=False):
    metadata = json.loads((results / "run.json").read_text())
    system, _ = trial_prompt(cases[0], json_plan)
    if metadata["system_sha256"] != sha256(system.encode()).hexdigest():
        raise ValueError(
            "The saved system prompt does not match the requested edit protocol."
        )
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for case in cases:
        name = case["name"]
        data = json.loads((results / f"{name}.json").read_text())
        _, expected_prompt = trial_prompt(case, json_plan)
        if data["case"] != {
            "id": name,
            "family": case["family"],
            "prompt": expected_prompt,
        }:
            raise ValueError(f"Saved brief differs for {name}.")
        for variant, result in data["results"].items():
            row = {"case": name, "variant": variant, "tokens": result["tokens"]}
            try:
                if not result["completed"]:
                    raise ValueError("The edit list did not terminate.")
                edits = (
                    read_plan(
                        case, result["content"], resolve_attachments=resolve_attachments
                    )
                    if json_plan
                    else result["content"]
                )
                source = apply_rig_edits(case, edits)
                preflight(case, {"finish_reason": "stop", "content": source})
                row["motion"] = check(parse_scene(source), case, grid=True)
            except ValueError as error:
                row["error"] = str(error)
            else:
                (output / f"{name}-{variant}.scene").write_text(source)
            rows.append(row)
    (output / "report.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(json.dumps(rows, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--score", type=Path)
    parser.add_argument("--json-plan", action="store_true")
    parser.add_argument("--resolve-attachments", action="store_true")
    args = parser.parse_args()
    if args.resolve_attachments and not (args.json_plan and args.score):
        parser.error("--resolve-attachments requires --json-plan and --score.")
    cases = json.loads(args.manifest.read_text())["scenes"]
    if not cases or len({case["name"] for case in cases}) != len(cases):
        raise ValueError("Expected a nonempty set of uniquely named development cases.")
    gate = json.loads((ROOT / "benchmarks/rigging/v2/manifest.json").read_text())[
        "cases"
    ]
    held_families = {entry["family"] for entry in gate}
    held_prompts = {" ".join(entry["prompt"].casefold().split()) for entry in gate}
    if any(
        case["family"] in held_families
        or " ".join(case["prompt"].casefold().split()) in held_prompts
        for case in cases
    ):
        raise ValueError("The geometry-first experiment is development-only.")
    if args.score:
        score(
            cases,
            args.score,
            args.output,
            json_plan=args.json_plan,
            resolve_attachments=args.resolve_attachments,
        )
    else:
        prepare(cases, args.output, json_plan=args.json_plan)


if __name__ == "__main__":
    main()
