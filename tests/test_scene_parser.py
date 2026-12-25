import json
from pathlib import Path

import pytest
from bbgen_compiler import Cuboid, Group, Plane, SceneError, parse_scene

FIXTURES = Path(__file__).parent / "fixtures" / "dsl-v0.1"


def test_hinge_golden_scene():
    scene = parse_scene((FIXTURES / "hinge.scene").read_text())
    assert [type(node) for node in scene.nodes] == [Cuboid, Group, Plane, Cuboid]
    assert scene.nodes[0].parent == "hinge"
    assert scene.nodes[0].rotation_deg == (0.0, 90.0, 0.0)
    assert scene.nodes[0].span.line == 3
    assert scene.nodes[2].size == (2.0, 4.0)
    assert scene.to_canonical_json() == (FIXTURES / "hinge.ir.json").read_text()


@pytest.mark.parametrize(
    ("fixture", "code", "line", "column"),
    [
        ("plane_size", "invalid_syntax", 2, 20),
        ("cycle", "hierarchy_cycle", 3, 20),
        ("unknown_material", "unknown_material", 2, 22),
        ("duplicate_field", "duplicate_field", 2, 24),
    ],
)
def test_invalid_golden_scene(fixture, code, line, column):
    with pytest.raises(SceneError) as result:
        parse_scene((FIXTURES / f"{fixture}.scene").read_text())
    diagnostic = result.value.as_dict()
    assert diagnostic["code"] == code
    assert diagnostic["span"]["line"] == line
    assert diagnostic["span"]["column"] == column


def test_canonical_json_normalizes_order_defaults_and_numbers():
    first = "scene 0.1\r\ncuboid shape size=1,2,3 rotation_deg=-90,0,0\r\n group root  "
    second = (
        "scene 0.1\n"
        "group root pivot=-0,0,0\n"
        "cuboid shape rotation_deg=270,360,0 size=1.0,2e0,3 center=0,0,0\n"
    )
    result = parse_scene(first).to_canonical_json()
    assert result == parse_scene(second).to_canonical_json()
    assert json.loads(result)["nodes"][1]["translation"] == [0.0, 0.0, 0.0]
    assert json.loads(result)["nodes"][1]["rotation_deg"] == [270.0, 0.0, 0.0]


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("", "invalid_header"),
        ("scene 0.2\nunsupported source", "unsupported_version"),
        ("scene 0.1\ngroupbody", "invalid_syntax"),
        ("scene 0.1\nplane p size=3,", "invalid_syntax"),
        ("scene 0.1\nplane p", "missing_field"),
        ("scene 0.1\nplane p size=1,0", "size_range"),
        ("scene 0.1\nplane p size=1,1e9999", "number_range"),
        ("scene 0.1\ngroup p\ngroup p", "duplicate_id"),
        ("scene 0.1\ncuboid p size=1,2,3\ngroup g parent=p", "invalid_parent"),
        (
            "scene 0.1\n"
            + "\n".join(f"group g{i} parent=g{i + 1}" for i in range(65))
            + "\ngroup g65",
            "hierarchy_depth",
        ),
    ],
)
def test_bounds_and_malformed_source(source, code):
    with pytest.raises(SceneError) as result:
        parse_scene(source)
    assert result.value.code == code
