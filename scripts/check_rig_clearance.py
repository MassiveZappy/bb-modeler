"""Check named cuboid contacts and clearance at sampled development poses."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np
from bbgen_compiler import Cuboid, parse_scene
from bbgen_compiler.geometry import compile_transforms
from build_rig_proofs import pose_scene


def box_axis_gap(left, right):
    """Return the largest signed gap on the separating axes of two cuboids."""
    if not isinstance(left.node, Cuboid) or not isinstance(right.node, Cuboid):
        raise ValueError("Contact and clearance pairs must be cuboids.")
    a_axes = np.asarray(left.transform.rotation).T
    b_axes = np.asarray(right.transform.rotation).T
    axes = [*a_axes, *b_axes, *(np.cross(a, b) for a in a_axes for b in b_axes)]
    a_corners = np.asarray(left.world_corners())
    b_corners = np.asarray(right.world_corners())
    gaps = []
    for axis in axes:
        norm = np.linalg.norm(axis)
        if norm < 1e-9:
            continue
        a_proj, b_proj = a_corners @ (axis / norm), b_corners @ (axis / norm)
        gaps.append(max(a_proj.min() - b_proj.max(), b_proj.min() - a_proj.max()))
    return float(max(gaps))


def check(scene, case, *, grid=False):
    samples = {}
    rest = {
        item.node.id: item.world_corners()
        for item in compile_transforms(scene)
        if item.world_corners()
    }
    joints = case["joints"]
    fractions = (0, 0.25, 0.5, 0.75, 1)
    samples_by_pose = {tuple(0 for _ in joints): "rest"}
    for index, name in enumerate(joints):
        for fraction in fractions[1:]:
            vector = tuple(fraction if index == i else 0 for i in range(len(joints)))
            samples_by_pose[vector] = (
                name if fraction == 1 else f"{name} {fraction:.0%}"
            )
    if grid and len(joints) > 3:
        raise ValueError("A regular clearance grid supports at most three joints.")
    combinations = (
        product(fractions, repeat=len(joints))
        if grid
        else ((fraction,) * len(joints) for fraction in fractions)
    )
    for vector in combinations:
        samples_by_pose.setdefault(
            vector, "combined " + "/".join(f"{value:.0%}" for value in vector)
        )
    for vector, channel in samples_by_pose.items():
        controls = {
            name: {
                **joint,
                "pose": joint["rest"] + part * (joint["pose"] - joint["rest"]),
            }
            for (name, joint), part in zip(joints.items(), vector, strict=True)
        }
        posed = pose_scene(scene, controls, "pose")
        nodes = {item.node.id: item for item in compile_transforms(posed)}
        if channel in case.get("moves", {}):
            actual = {
                name
                for name, points in rest.items()
                if not np.allclose(
                    points, nodes[name].world_corners(), rtol=0, atol=1e-7
                )
            }
            expected = set(case["moves"][channel])
            if actual != expected:
                raise ValueError(
                    f"{case['name']} {channel}: missing motion {sorted(expected - actual)}; "
                    f"unexpected motion {sorted(actual - expected)}."
                )
        for key, tolerance in (("contacts", 0.05), ("clearance", 0.01)):
            for first, second in case.get(key, []):
                gap = box_axis_gap(nodes[first], nodes[second])
                if (key == "contacts" and gap > tolerance) or (
                    key == "clearance" and gap < -tolerance
                ):
                    raise ValueError(
                        f"{case['name']} {channel}: "
                        f"{first}/{second} violates {key} (axis gap {gap:.3f})."
                    )
                samples.setdefault(key, []).append(gap)
    return {
        key: {
            "checks": len(values),
            "min_axis_gap": min(values),
            "max_axis_gap": max(values),
        }
        for key, values in samples.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument(
        "--grid",
        action="store_true",
        help="Check all combinations of sampled joint settings.",
    )
    args = parser.parse_args()
    results = {}
    for case in json.loads(args.manifest.read_text())["scenes"]:
        scene = parse_scene((args.scenes / f"{case['name']}.scene").read_text())
        results[case["name"]] = check(scene, case, grid=args.grid)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
