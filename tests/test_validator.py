from dataclasses import replace

import pytest
from bbgen_compiler import parse_scene
from bbgen_compiler.materials import UVRect, compile_atlas
from bbgen_validator import ValidationPolicy, validate_scene, validate_source


@pytest.mark.parametrize(
    ("record", "code"),
    [
        ("plane sign size=1,0", "size_range"),
        ("group root translation=0,0,1e9999", "number_range"),
        ("group root parent=unknown", "invalid_parent"),
        ("group root parent=root", "hierarchy_cycle"),
        ("cuboid body size=1,1,1 material=undeclared", "unknown_material"),
    ],
)
def test_hard_structural_errors_keep_source_diagnostics(record, code):
    report = validate_source(f"scene 0.1\n{record}")
    assert not report.valid
    assert report.errors[0].code == code
    assert report.to_dict()["errors"][0]["span"]["line"] == 2


def test_uv_errors_and_world_bounds_are_hard_failures():
    scene = parse_scene("scene 0.1\nplane a size=2,2 translation=5,0,0")
    atlas = compile_atlas(scene)
    bad_uv = replace(atlas.faces[0], rect=UVRect(0, 0, 999, 999))
    report = validate_scene(
        scene,
        atlas=replace(atlas, faces=(bad_uv, bad_uv)),
        policy=ValidationPolicy(world_limit=4),
    )
    assert not report.valid
    assert {error.code for error in report.errors} == {
        "world_bounds",
        "uv_bounds",
        "unexpected_uv",
    }
    assert (
        validate_scene(scene, atlas=replace(atlas, faces=())).errors[0].code
        == "missing_uv"
    )
    assert validate_scene(scene, atlas=atlas).valid


def test_overlaps_and_floating_are_soft_and_can_be_intentional():
    source = (
        "scene 0.1\n"
        "cuboid base size=4,2,4 center=0,1,0\n"
        "cuboid supported size=1,2,1 center=0,2.8,0\n"
        "cuboid floating size=1,1,1 center=8,3,0"
    )
    defaults = validate_source(source, policy=ValidationPolicy(complexity_warning=2))
    assert defaults.valid
    assert [(warning.code, warning.nodes) for warning in defaults.warnings] == [
        ("complexity", ()),
        ("possible_overlap", ("base", "supported")),
        ("possible_floating", ("floating",)),
    ]
    intentional = ValidationPolicy(
        allow_overlap=frozenset({frozenset({"base", "supported"})}),
        allow_floating=frozenset({"floating"}),
    )
    assert validate_source(source, policy=intentional).warnings == ()
