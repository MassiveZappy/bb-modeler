import pytest
from bbgen_compiler import parse_scene
from bbgen_compiler.rig_edits import apply_rig_records

SOURCE = """scene 0.1
group assembly
group tilted parent=assembly rotation_deg=0,0,45
cuboid lid parent=assembly center=0,1,0 size=2,0.2,2
"""


def test_rig_records_add_a_movable_group_without_changing_the_shape():
    source = apply_rig_records(
        SOURCE, "group lid_hinge parent=assembly pivot=0,1,-1\nparent lid lid_hinge\n"
    )
    nodes = {node.id: node for node in parse_scene(source).nodes}
    assert nodes["lid"].parent == "lid_hinge"
    assert nodes["lid"].center == (0, 1, 0)
    assert nodes["lid_hinge"].pivot == (0, 1, -1)


@pytest.mark.parametrize(
    "edits",
    [
        "group hinge parent=tilted\nparent lid hinge",
        "group hinge parent=assembly\nparent lid unknown",
        "group assembly\nparent lid assembly",
        "group hinge parent=assembly rotation_deg=0,0,10\nparent lid hinge",
        "group hinge parent=assembly\ncuboid lid size=2,2,2",
    ],
)
def test_rig_records_reject_bad_graphs_and_geometry_changes(edits):
    with pytest.raises(ValueError):
        apply_rig_records(SOURCE, edits)
