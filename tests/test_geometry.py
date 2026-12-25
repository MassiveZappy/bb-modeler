import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest
from bbgen_compiler import parse_scene
from bbgen_compiler.geometry import compile_transforms

HINGE = Path(__file__).parent / "fixtures" / "dsl-v0.1" / "hinge.scene"


def test_nested_hinge_world_pivots_center_and_corner():
    compiled = {
        row.node.id: row for row in compile_transforms(parse_scene(HINGE.read_text()))
    }
    assert compiled["hinge"].world_pivot == (11, 0, 0)
    assert compiled["hinge"].transform.point((0, 0, 0)) == (11, -1, 0)

    door = compiled["door"]
    assert door.world_pivot == (10, 0, 0)
    assert door.transform.point(door.node.center) == (10, 0, -2)
    assert door.world_corners()[-1] == (9, 0.5, -4)
    assert door.bounds() == ((9, -0.5, -4), (11, 0.5, 0))


def test_plane_front_winding_and_bounds():
    compiled = {
        row.node.id: row for row in compile_transforms(parse_scene(HINGE.read_text()))
    }
    panel = compiled["panel"]
    assert panel.world_corners() == ((-4, 2, 6), (-4, 2, 2), (-2, 2, 2), (-2, 2, 6))
    assert panel.transform.direction((0, 0, 1)) == (0, -1, 0)
    assert panel.bounds() == ((-4, 2, 2), (-2, 2, 6))
    assert compiled["hinge"].bounds() is None


def test_rotation_order_and_non_quarter_turn():
    scene = parse_scene(
        "scene 0.1\n"
        "cuboid axes size=2,4,6 rotation_deg=90,90,0\n"
        "group diagonal rotation_deg=0,45,0"
    )
    axes, diagonal = compile_transforms(scene)
    assert axes.transform.point((1, 2, 3)) == (2, -3, -1)
    assert diagonal.transform.direction((0, 0, 1)) == pytest.approx(
        (0.7071067811865475, 0, 0.7071067811865476)
    )


def test_compiled_world_hash_ignores_record_order():
    version, *records = HINGE.read_text().splitlines()

    def world_hash(lines):
        source = "\n".join([version, *lines])
        rows = [
            {"id": item.node.id, "transform": asdict(item.transform)}
            for item in compile_transforms(parse_scene(source))
        ]
        return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()

    assert world_hash(records) == world_hash(reversed(records))
