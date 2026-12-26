"""Apply a geometry-preserving group and reparent edit list to a scene."""

from math import isclose

from .geometry import compile_transforms
from .parser import SOURCE_LIMIT, parse_scene


def apply_rig_records(source: str, edits: str) -> str:
    """Return a rigged source after verifying its rest geometry is unchanged."""
    if len(edits.encode("utf-8")) > SOURCE_LIMIT:
        raise ValueError("Rig edit list exceeds the scene size limit.")
    original = parse_scene(source)
    existing = {node.id for node in original.nodes}
    groups = {}
    parents = {}
    for line in edits.splitlines():
        fields = line.split()
        if not fields:
            continue
        if (
            2 <= len(fields) <= 4
            and fields[0] == "group"
            and all(field.startswith(("parent=", "pivot=")) for field in fields[2:])
        ):
            identifier = fields[1]
            if identifier in existing or identifier in groups:
                raise ValueError(f"Rig group {identifier!r} must be a new unique ID.")
            groups[identifier] = " ".join(fields)
        elif len(fields) == 3 and fields[0] == "parent" and fields[1] not in parents:
            parents[fields[1]] = fields[2]
        else:
            raise ValueError("Use only new group records or parent CHILD GROUP edits.")
    if not groups or not parents:
        raise ValueError(
            "Rig edits must declare a new group and reparent source geometry."
        )
    if set(parents) - existing or set(parents.values()) - groups.keys():
        raise ValueError(
            "Reparent edits must move existing nodes under new rig groups."
        )

    output = []
    for line in source.splitlines():
        fields = line.split()
        if (
            len(fields) > 1
            and fields[0] in {"cuboid", "plane", "group"}
            and fields[1] in parents
        ):
            assignments = [item for item in fields if not item.startswith("parent=")]
            assignments.append(f"parent={parents[fields[1]]}")
            line = " ".join(assignments)
        output.append(line)
    result = "\n".join([*output, *groups.values()]) + "\n"
    rigged = parse_scene(result)
    before = {
        item.node.id: item.world_corners() for item in compile_transforms(original)
    }
    for item in compile_transforms(rigged):
        identifier = item.node.id
        corners = item.world_corners()
        if corners and any(
            not isclose(a, b, rel_tol=0, abs_tol=1e-7)
            for previous, new in zip(before[identifier], corners, strict=True)
            for a, b in zip(previous, new, strict=True)
        ):
            raise ValueError(f"Rig edits change the rest geometry of {identifier!r}.")
    return result
