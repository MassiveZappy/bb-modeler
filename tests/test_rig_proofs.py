import json
from math import cos, radians, sin

import pytest
from bbgen_blockbench_bridge import export_bbmodel
from bbgen_compiler import parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.scene import Cuboid

from scripts.build_rig_proofs import ROOT, pose_scene, verify_round_trip


def load(name, directory=ROOT):
    manifest = json.loads((directory / "manifest.json").read_text())
    entry = next(entry for entry in manifest["scenes"] if entry["name"] == name)
    rest = parse_scene((directory / f"{name}.scene").read_text())
    posed = pose_scene(rest, entry["joints"], "pose")
    for scene in (rest, posed):
        verify_round_trip(scene, export_bbmodel(scene, name=name))
    return (
        {item.node.id: item for item in compile_transforms(rest)},
        {item.node.id: item for item in compile_transforms(posed)},
    )


def center(item):
    return item.transform.point(item.node.center)


def yaw(point, pivot, degrees):
    x, y, z = point
    px, _, pz = pivot
    angle = radians(degrees)
    return (
        px + (x - px) * cos(angle) + (z - pz) * sin(angle),
        y,
        pz - (x - px) * sin(angle) + (z - pz) * cos(angle),
    )


def test_radio_knob_rotates_only_its_own_geometry():
    rest, posed = load("field_radio")
    assert posed["tuning_knob"].world_pivot == pytest.approx((2.2, 3.05, 1.73))
    assert center(posed["dial_a"]) == pytest.approx(center(rest["dial_a"]))
    assert center(posed["tuning_marker"]) == pytest.approx((1.95, 3.05, 1.95))
    for part in set(rest) - {"tuning_knob", "dial_a", "tuning_marker"}:
        assert posed[part].transform == rest[part].transform


def test_pangolin_tail_propagates_each_joint_and_leaves_body_fixed():
    rest, posed = load("pine_pangolin")
    assert posed["tail"].world_pivot == pytest.approx((0, 1.05, -2.1))
    assert posed["tail_mid_joint"].world_pivot == pytest.approx((0, 0.90, -3.11))
    assert posed["tail_tip_joint"].world_pivot == pytest.approx(
        yaw((0.06, 0.65, -3.98), (0, 0.90, -3.11), 35)
    )
    assert center(posed["tail_tip"]) == pytest.approx(
        yaw(yaw((0.19, 0.61, -4.3), (0.06, 0.65, -3.98), 25), (0, 0.90, -3.11), 35)
    )
    assert center(posed["nose"]) == pytest.approx(
        yaw(center(rest["nose"]), (0, 1.2, 1.84), 20)
    )
    for part in ("belly", "armor_back", "paw_a", "paw_b", "paw_c", "paw_d"):
        assert posed[part].transform == rest[part].transform


def test_seahorse_fin_is_solid_and_centered_on_its_joint():
    rest, posed = load("reef_seahorse", ROOT / "fourth")
    fin = rest["back_fin"]
    assert isinstance(fin.node, Cuboid)
    low, high = fin.bounds()
    assert low[0] == pytest.approx(-high[0])
    assert low[0] < high[0]
    assert rest["dorsal_fin"].world_pivot == pytest.approx((0, 3.58, -0.76))
    assert posed["dorsal_fin"].world_pivot == rest["dorsal_fin"].world_pivot
    assert center(posed["back_fin"]) == pytest.approx(
        yaw(center(fin), rest["dorsal_fin"].world_pivot, 32)
    )


def test_frog_front_legs_stay_fixed_when_the_hind_legs_pose():
    rest, posed = load("reed_frog", ROOT / "fourth")
    for side in ("l", "r"):
        for part in (f"front_leg_{side}", f"front_foot_{side}"):
            assert rest[part].node.parent == "assembly"
            assert rest[part].world_corners() == posed[part].world_corners()
        assert (
            rest[f"toe_{side}"].world_corners() != posed[f"toe_{side}"].world_corners()
        )


def test_lifter_raises_the_carriage_and_forks_without_moving_the_mast():
    rest, posed = load("dock_lifter", ROOT / "fifth")
    for part in ("carriage", "tine_a", "tine_b"):
        x, y, z = center(rest[part])
        assert center(posed[part]) == pytest.approx((x, y + 2, z))
    for part in ("mast_a", "mast_b", "chassis", "wheel_a"):
        assert rest[part].world_corners() == posed[part].world_corners()
