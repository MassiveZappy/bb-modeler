"""Generate and preflight teacher-authored rig candidates for manual review."""

import argparse
import json
from dataclasses import asdict
from math import isclose
from pathlib import Path

from bbgen_compiler import Cuboid, Group, parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_factory.teacher import TeacherClient
from bbgen_validator import validate_scene
from build_rig_proofs import build, pose_scene
from build_rig_review import review_sheet

ROOT = Path(__file__).resolve().parents[1]


def check_motion(scene, case):
    rest = {item.node.id: item for item in compile_transforms(scene)}
    for child, parent in case["parents"].items():
        if child not in rest or rest[child].node.parent != parent:
            raise ValueError(f"Expected {child} to have direct parent {parent}.")
    fixed = set()
    for name in case["fixed"]:
        if name not in rest:
            raise ValueError(f"Expected fixed node {name}.")
        parts = {name}
        while children := {
            node
            for node, item in rest.items()
            if item.node.parent in parts and node not in parts
        }:
            parts.update(children)
        witnesses = {part for part in parts if isinstance(rest[part].node, Cuboid)}
        if not witnesses:
            raise ValueError(f"Expected solid geometry under fixed node {name}.")
        fixed.update(witnesses)
    for name, joint in case["joints"].items():
        if name not in rest or not isinstance(rest[name].node, Group):
            raise ValueError(f"Expected joint group {name}.")
        moving = set(case["moves"][name])
        for part in moving:
            if part not in rest or not isinstance(rest[part].node, Cuboid):
                raise ValueError(f"Expected solid cuboid {part}.")
        posed = compile_transforms(pose_scene(scene, {name: joint}, "pose"))
        for item in posed:
            part = item.node.id
            if part not in moving and part not in fixed:
                continue
            changed = item.world_corners() != rest[part].world_corners()
            if changed != (part in moving):
                raise ValueError(f"Incorrect response of {part} to posing {name}.")


def check_rest_preserved(source, scene):
    before = {
        item.node.id: item
        for item in compile_transforms(source)
        if item.world_corners()
    }
    after = {
        item.node.id: item for item in compile_transforms(scene) if item.world_corners()
    }
    source_palette = {entry.id: entry.color for entry in source.materials}
    target_palette = {entry.id: entry.color for entry in scene.materials}
    if source_palette != target_palette or before.keys() != after.keys():
        raise ValueError(
            "The rig must preserve the source palette and every primitive ID."
        )
    for name, original in before.items():
        edited = after[name]
        if (
            original.node.kind != edited.node.kind
            or original.node.material != edited.node.material
            or original.node.size != edited.node.size
            or any(
                not isclose(a, b, abs_tol=1e-7)
                for left, right in zip(
                    original.world_corners(), edited.world_corners(), strict=True
                )
                for a, b in zip(left, right, strict=True)
            )
        ):
            raise ValueError(f"The rig changes source geometry or material for {name}.")


def source_seed(case):
    return (ROOT / "examples/seeds" / case["source_seed"]).read_text()


def preflight(case, record):
    if record["finish_reason"] != "stop":
        raise ValueError("Return a shorter complete scene within the token budget.")
    scene = parse_scene(record["content"].strip())
    report = validate_scene(scene)
    if not report.valid:
        raise ValueError("; ".join(issue.message for issue in report.errors))
    if "source_seed" in case:
        check_rest_preserved(parse_scene(source_seed(case)), scene)
    check_motion(scene, case)
    for fraction in (0, 0.25, 0.5, 0.75, 1):
        controls = {
            name: {
                **joint,
                "pose": joint["rest"] + fraction * (joint["pose"] - joint["rest"]),
            }
            for name, joint in case["joints"].items()
        }
        tested = pose_scene(scene, controls, "pose")
        bounds = {item.node.id: item.bounds() for item in compile_transforms(tested)}
        for left, right in case.get("contacts", []):
            if not bounds.get(left) or not bounds.get(right):
                raise ValueError(f"Missing contact geometry for {left} or {right}.")
            (a_min, a_max), (b_min, b_max) = bounds[left], bounds[right]
            if any(
                max(a0, b0) - min(a1, b1) > 0.05
                for a0, a1, b0, b1 in zip(a_min, a_max, b_min, b_max, strict=True)
            ):
                raise ValueError(
                    f"{left} and {right} have a gap at {fraction:.0%} of the combined pose."
                )


def replay(output, archive, case):
    path = archive / f"{case['name']}-generation.json"
    attempts = json.loads(path.read_text())
    for record in attempts:
        try:
            preflight(case, record)
        except ValueError:
            continue
        (output / path.name).write_bytes(path.read_bytes())
        save_candidate(output, case, record)
        return True
    return False


def save_candidate(output, case, record):
    (output / f"{case['name']}.scene").write_text(record["content"].strip() + "\n")
    case["provenance"] = {
        "kind": "teacher_generated",
        "model": record["model"],
        "method": record.get(
            "method", "rig_existing_dsl" if "source_seed" in case else "text_to_dsl"
        ),
    }


def apply_rig_edits(case, content):
    groups, parents = [], {}
    for line in content.strip().splitlines():
        fields = line.split()
        if len(fields) in (3, 4) and fields[0] == "group":
            groups.append(line)
        elif len(fields) == 3 and fields[0] == "parent" and fields[1] not in parents:
            parents[fields[1]] = fields[2]
        else:
            raise ValueError("Use only new group records or parent CHILD GROUP edits.")
    source = source_seed(case)
    scene = parse_scene(source)
    existing = {node.id: node for node in scene.nodes}
    if set(parents) - existing.keys():
        raise ValueError("Parent edits must name existing source nodes.")
    lines = []
    for line in source.splitlines():
        fields = line.split()
        if len(fields) > 1 and fields[1] in parents and fields[0] != "material":
            fields = [field for field in fields if not field.startswith("parent=")]
            fields.append(f"parent={parents[fields[1]]}")
            line = " ".join(fields)
        lines.append(line)
    return "\n".join([*lines, *groups]) + "\n"


def generate(client, case, system, output, *, motion_brief_only=False):
    requirements = {key: case[key] for key in ("joints", "parents", "fixed", "moves")}
    prompt = (
        case["prompt"]
        + "\nUse these exact node IDs and direct parents. Emit the rest pose."
        + "\nPut pivots inside the attachment between the rigid parts. "
        + "Use unique IDs across all nodes. The required moving parts are cuboids. Fixed IDs may name cuboids or groups with cuboid children. "
        + "Add other geometry needed for the silhouette."
        + "\n"
        + json.dumps(requirements)
        + "\n"
        + case.get("generation_guidance", "")
    )
    if motion_brief_only:
        if "source_seed" not in case or not case.get("edit_only"):
            raise ValueError(
                "Motion-brief trials require a source and rig edit records."
            )
        prompt = (
            case["prompt"]
            + "\nUse these joint IDs in the requested order: "
            + ", ".join(case["joints"])
            + ". Infer which parts belong to each joint and locate the pivots from the geometry."
            + "\nPreserve the geometry and use the same source coordinate frame."
        )
    if "source_seed" in case:
        prompt += (
            "\nUser-supplied base scene. Preserve its exact rest geometry:\n"
            + source_seed(case)
        )
    request = prompt
    if case.get("edit_only"):
        system = (
            "Output only new group records and reparent edits, one per line. "
            "Example edit records for an unrelated example:\n"
            "group lid_hinge parent=assembly pivot=0,2,-1\n"
            "parent lid_panel lid_hinge\n"
            "The second line is exactly three words: parent, the existing node ID, and its new group ID. "
            "Use the group records' parent= field for nested groups. "
            "Group records support parent= and pivot= fields only in this task. "
            "Do not emit an axis= field, fences, a scene header, or material and shape records."
        )
        prompt += "\nReturn the group records and the three-word reparent edits shown in the system example."
        request = prompt
    attempts = []
    for _ in range(2):
        answer = client.generate(system, request, max_tokens=1800)
        record = asdict(answer)
        record["request"] = request
        attempts.append(record)
        try:
            if case.get("edit_only") and record["finish_reason"] == "stop":
                record["edits"] = record["content"]
                record["content"] = apply_rig_edits(case, record["edits"])
                record["method"] = "rig_edit_records"
            preflight(case, record)
        except ValueError as error:
            record["error"] = str(error)
            request = f"{prompt}\nFix this validation failure: {error}"
        else:
            save_candidate(output, case, record)
            break
    (output / f"{case['name']}-generation.json").write_text(
        json.dumps(attempts, indent=2) + "\n"
    )
    return "error" not in attempts[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--motion-brief-only", action="store_true")
    parser.add_argument("--replay", type=Path, help="Recheck an archived teacher trial")
    parser.add_argument(
        "--case", action="append", help="Restrict the trial to named cases"
    )
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / "examples/rigs/teacher/manifest.json"
    )
    args = parser.parse_args()
    client = None
    if args.replay is None:
        client = TeacherClient.from_env(socket_timeout=120)
        client.probe()
    system = (ROOT / "benchmarks/text_to_dsl/v0.1/system.txt").read_text()
    manifest = json.loads(args.manifest.read_text())
    holdout = json.loads((ROOT / "benchmarks/rigging/v2/manifest.json").read_text())[
        "cases"
    ]
    held_families = {case["family"] for case in holdout}
    held_prompts = {" ".join(case["prompt"].casefold().split()) for case in holdout}
    if any(
        case["family"] in held_families
        or " ".join(case["prompt"].casefold().split()) in held_prompts
        for case in manifest["scenes"]
    ):
        raise ValueError("A release-gate case appeared in a teacher training trial.")
    args.output.mkdir(parents=True, exist_ok=False)
    accepted = []
    for case in manifest["scenes"]:
        if args.case and case["name"] not in args.case:
            continue
        if args.replay:
            passed = replay(args.output, args.replay, case)
        else:
            passed = generate(
                client,
                case,
                system,
                args.output,
                motion_brief_only=args.motion_brief_only,
            )
        print(
            case["name"],
            "preflight passed" if passed else "preflight failed",
            flush=True,
        )
        if passed:
            accepted.append(case)
    (args.output / "manifest.json").write_text(
        json.dumps({"scenes": accepted}, indent=2) + "\n"
    )
    if accepted:
        build(args.output, args.output)
        (args.output / "review.html").write_text(
            review_sheet(accepted), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
