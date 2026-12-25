import json
from pathlib import Path

import pytest
from bbgen_blockbench_bridge import (
    BlockbenchImportError,
    export_bbmodel,
    import_bbmodel,
)
from bbgen_compiler import parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.materials import DEFAULT_COLOR

HINGE = Path(__file__).parent / "fixtures" / "dsl-v0.1" / "hinge.scene"


def test_supported_export_import_preserves_world_geometry_pivots_and_colors():
    source = parse_scene(HINGE.read_text())
    imported = parse_scene(import_bbmodel(export_bbmodel(source, name="hinge")))
    old_colors = {material.id: material.color for material in source.materials}
    new_colors = {material.id: material.color for material in imported.materials}
    for old, new in zip(
        compile_transforms(source), compile_transforms(imported), strict=True
    ):
        assert (new.node.id, new.node.kind, new.node.parent) == (
            old.node.id,
            old.node.kind,
            old.node.parent,
        )
        assert new.world_pivot == pytest.approx(old.world_pivot)
        for old_corner, new_corner in zip(
            old.world_corners(), new.world_corners(), strict=True
        ):
            assert new_corner == pytest.approx(old_corner)
        if old.world_corners():
            assert new_colors.get(new.node.material, DEFAULT_COLOR) == old_colors.get(
                old.node.material, DEFAULT_COLOR
            )


def test_import_rejects_non_plane_mesh():
    project = json.loads(export_bbmodel(parse_scene(HINGE.read_text()), name="hinge"))
    mesh = next(e for e in project["elements"] if e["type"] == "mesh")
    mesh["vertices"]["v004"][2] = 1
    with pytest.raises(BlockbenchImportError, match="local XY rectangle"):
        import_bbmodel(json.dumps(project))


def test_import_rejects_checker_that_cannot_be_written_as_solid_dsl():
    source = parse_scene(
        "scene 0.1\nmaterial blue #0000FF\nmaterial red #FF0000\n"
        "plane p size=4,4 material=blue"
    )
    project = export_bbmodel(source, name="checker", checker_colors={"blue": "red"})
    with pytest.raises(BlockbenchImportError, match="solid opaque color"):
        import_bbmodel(project)


def test_import_rejects_bad_atlas_bounds_and_outliner():
    source = parse_scene("scene 0.1\nplane p size=1,1")
    model = json.loads(export_bbmodel(source, name="plane"))
    uv = model["elements"][0]["faces"]["front001"]["uv"]
    original = uv["v001"][0]
    uv["v001"][0] = -1
    with pytest.raises(BlockbenchImportError, match="Quad UVs"):
        import_bbmodel(json.dumps(model))
    uv["v001"][0] = original
    model["outliner"].append(model["outliner"][0])
    with pytest.raises(
        BlockbenchImportError, match="invalid, duplicate, or misplaced node"
    ):
        import_bbmodel(json.dumps(model))
