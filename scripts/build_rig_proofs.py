"""Validate, round-trip and render editable rig proofs."""

import argparse
import json
from dataclasses import replace
from math import isclose
from pathlib import Path

from bbgen_blockbench_bridge import export_bbmodel, import_bbmodel
from bbgen_compiler import parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.materials import compile_atlas
from bbgen_compiler.scene import Group
from bbgen_renderer import Camera, render
from bbgen_validator import validate_scene

ROOT = Path(__file__).resolve().parents[1] / "examples" / "rigs"


def pose_scene(scene, joints, state):
    nodes = {node.id: node for node in scene.nodes}
    replacements = {}
    for name, joint in joints.items():
        node = nodes[name]
        axis = "XYZ".index(joint["axis"])
        channel = joint.get("channel", "rotation_deg")
        if channel not in {"rotation_deg", "translation"} or not isinstance(
            node, Group
        ):
            raise ValueError(f"Invalid pose channel or group for {name}.")
        values = list(getattr(node, channel))
        rest, desired = joint["rest"], joint[state]
        if channel == "rotation_deg":
            rest, desired = rest % 360, desired % 360
        if not isclose(values[axis], rest, abs_tol=1e-9):
            raise ValueError(f"Invalid rest joint {name}.")
        values[axis] = desired
        replacements[name] = replace(node, **{channel: tuple(values)})
    return replace(
        scene, nodes=tuple(replacements.get(node.id, node) for node in scene.nodes)
    )


def verify_round_trip(scene, project):
    imported = parse_scene(import_bbmodel(project))
    original = compile_transforms(scene)
    restored = compile_transforms(imported)
    for left, right in zip(original, restored, strict=True):
        if (left.node.id, left.node.parent, left.node.kind) != (
            right.node.id,
            right.node.parent,
            right.node.kind,
        ):
            raise ValueError(f"Round trip changed hierarchy for {left.node.id}.")
        left_points = (left.world_pivot, *left.world_corners())
        right_points = (right.world_pivot, *right.world_corners())
        if any(
            not isclose(a, b, abs_tol=1e-6)
            for lhs, rhs in zip(left_points, right_points, strict=True)
            for a, b in zip(lhs, rhs, strict=True)
        ):
            raise ValueError(f"Round trip changed transforms for {left.node.id}.")


def build(output, source_dir=ROOT):
    output.mkdir(parents=True, exist_ok=True)
    for entry in json.loads((source_dir / "manifest.json").read_text())["scenes"]:
        name = entry["name"]
        source = parse_scene((source_dir / f"{name}.scene").read_text())
        for state in ("rest", "pose"):
            scene = pose_scene(source, entry["joints"], state)
            report = validate_scene(scene, atlas=compile_atlas(scene))
            if not report.valid:
                raise ValueError(report.errors)
            stem = f"{name}-{state}"
            project = export_bbmodel(scene, name=name)
            verify_round_trip(scene, project)
            (output / f"{stem}.bbmodel").write_text(project)
            image = render(
                scene, camera=Camera(direction=tuple(entry["camera"])), size=(480, 360)
            )
            image.image.save(output / f"{stem}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    build(args.output, args.source_dir)


if __name__ == "__main__":
    main()
