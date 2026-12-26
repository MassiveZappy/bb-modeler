from bbgen_compiler import parse_scene

from scripts.diagnose_rig_symbols import conservative_repair, symbols


def test_conservative_repair_keeps_parent_on_the_group_and_avoids_taken_ids():
    source = """scene 0.1
group assembly
group lid parent=assembly pivot=0,1,0
cuboid lid parent=lid size=2,1,1 center=0,1,0
cuboid knob parent=lid size=1,1,1 center=0,2,0
cuboid knob parent=lid size=1,1,1 center=0,2,0
cuboid lid_shape parent=assembly size=1,1,1
"""
    repair = conservative_repair(source)
    nodes = {node.id: node for node in parse_scene(repair["source"]).nodes}
    assert nodes["lid"].kind == "group"
    assert nodes["lid_shape_2"].parent == "lid"
    assert nodes["knob"].parent == "lid"
    assert len(repair["changes"]) == 2


def test_conservative_repair_refuses_conflicting_groups_and_unresolved_parents():
    conflict = """scene 0.1
group joint pivot=0,1,0
group joint pivot=0,2,0
cuboid lid parent=joint size=2,1,1
"""
    assert conservative_repair(conflict) is None
    unresolved = """scene 0.1
group joint
group joint
cuboid lid parent=missing size=2,1,1
"""
    assert conservative_repair(unresolved) is None
    duplicates, parents = symbols(unresolved)
    assert set(duplicates) == {"joint"}
    assert [(part["id"], part["parent"]) for part in parents] == [("lid", "missing")]
