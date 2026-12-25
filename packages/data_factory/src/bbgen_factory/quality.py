"""Deterministic checks for geometry roles specified by factory recipes."""

from bbgen_compiler import Cuboid
from bbgen_compiler.geometry import compile_transforms

CONTACT_TOLERANCE = 0.001


def conveyor_issues(scene, slat_count):
    """Check a single horizontal belt and direct top contact for its named slats."""
    parts = {part.node.id: part for part in compile_transforms(scene)}
    expected = {f"slat_{index}" for index in range(1, slat_count + 1)}
    names = {name for name in parts if name.startswith("slat_")}
    if names != expected or "belt" not in parts:
        return [
            {
                "code": "conveyor_parts",
                "message": f"Use one belt cuboid named belt and exactly these slats: {', '.join(sorted(expected))}.",
            }
        ]
    issues = []
    bounds = {}
    for name in ("belt", *sorted(expected)):
        part = parts[name]
        # World AABB contact is exact for axis-aligned cuboids.
        if not isinstance(part.node, Cuboid) or any(
            abs(value) not in (0, 1) for row in part.transform.rotation for value in row
        ):
            issues.append(
                {
                    "code": "conveyor_alignment",
                    "message": f"{name} must be an axis-aligned cuboid.",
                }
            )
        else:
            bounds[name] = part.bounds()
    if issues:
        return issues
    belt_low, belt_high = bounds["belt"]
    for name in sorted(expected):
        low, high = bounds[name]
        shared_area = all(
            min(high[axis], belt_high[axis]) > max(low[axis], belt_low[axis])
            for axis in (0, 2)
        )
        if not shared_area or abs(low[1] - belt_high[1]) > CONTACT_TOLERANCE:
            issues.append(
                {
                    "code": "slat_belt_contact",
                    "message": f"{name} must touch the top of belt with positive XZ overlap.",
                }
            )
    return issues
