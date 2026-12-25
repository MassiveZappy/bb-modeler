"""Validate parsed scenes and optional per-face atlas assignments."""

import math
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from itertools import combinations

from bbgen_compiler import Cuboid, Plane, Scene, SceneError, SourceSpan, parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.materials import CUBOID_FACES, PLANE_FACES, TextureAtlas
from bbgen_compiler.scene import Vec3

EPSILON = 0.001
MAX_PAIR_CHECKS = 20_000
MAX_PAIR_WARNINGS = 100
DEFAULT_WORLD_LIMIT = 1_000_000.0


@dataclass(frozen=True, slots=True)
class Issue:
    code: str
    message: str
    nodes: tuple[str, ...] = ()
    span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class ValidationReport:
    errors: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "errors": [asdict(issue) for issue in self.errors],
            "warnings": [asdict(issue) for issue in self.warnings],
        }


@dataclass(frozen=True, slots=True)
class ValidationPolicy:
    world_limit: float = DEFAULT_WORLD_LIMIT
    complexity_warning: int = 128
    allow_floating: frozenset[str] = frozenset()
    allow_overlap: frozenset[frozenset[str]] = frozenset()


def _atlas_issues(scene: Scene, atlas: TextureAtlas) -> Iterator[Issue]:
    expected = {
        (node.id, face)
        for node in scene.nodes
        if isinstance(node, (Cuboid, Plane))
        for face in (CUBOID_FACES if isinstance(node, Cuboid) else PLANE_FACES)
    }
    if (
        type(atlas.width) is not int
        or type(atlas.height) is not int
        or atlas.width <= 0
        or atlas.height <= 0
    ):
        yield Issue("atlas_size", "Atlas dimensions must be positive integers.")
        return
    seen = set()
    for face in atlas.faces:
        key = (face.node_id, face.face)
        if key in seen or key not in expected:
            yield Issue(
                "unexpected_uv",
                f"Unexpected or duplicate UV for {key}.",
                (face.node_id,),
            )
        seen.add(key)
        rect = face.rect
        coordinates = (rect.left, rect.top, rect.right, rect.bottom)
        if (
            any(type(value) is not int for value in coordinates)
            or not 0 <= rect.left < rect.right <= atlas.width
            or not 0 <= rect.top < rect.bottom <= atlas.height
        ):
            yield Issue(
                "uv_bounds", f"UV for {key} is outside the atlas.", (face.node_id,)
            )
    for node, face in sorted(expected - seen):
        yield Issue("missing_uv", f"Missing UV for local face {face}.", (node,))


def _spatial_warnings(
    bounds: dict[str, tuple[Vec3, Vec3]], policy: ValidationPolicy
) -> Iterator[Issue]:
    supported = {name for name, (low, _) in bounds.items() if low[1] <= EPSILON}
    overlap_warnings = 0
    for index, (a, b) in enumerate(combinations(sorted(bounds), 2)):
        if index >= MAX_PAIR_CHECKS:
            yield Issue(
                "spatial_budget",
                "Stopped overlap and support analysis at the pair limit.",
            )
            return
        low_a, high_a = bounds[a]
        low_b, high_b = bounds[b]
        extents = tuple(
            min(high_a[i], high_b[i]) - max(low_a[i], low_b[i]) for i in range(3)
        )
        if min(extents[0], extents[2]) <= EPSILON:
            continue
        for upper, upper_low, lower_low, lower_high in (
            (a, low_a, low_b, high_b),
            (b, low_b, low_a, high_a),
        ):
            if (
                lower_low[1] < upper_low[1] - EPSILON
                and lower_high[1] >= upper_low[1] - EPSILON
            ):
                supported.add(upper)
        if extents[1] > EPSILON and frozenset((a, b)) not in policy.allow_overlap:
            if overlap_warnings < MAX_PAIR_WARNINGS:
                yield Issue("possible_overlap", "Cuboid world bounds overlap.", (a, b))
            overlap_warnings += 1
    if overlap_warnings > MAX_PAIR_WARNINGS:
        yield Issue(
            "overlap_warning_limit", "Additional overlap warnings were omitted."
        )
    for name in sorted(bounds.keys() - supported - policy.allow_floating):
        yield Issue(
            "possible_floating",
            "No lower cuboid or ground contact below this part.",
            (name,),
        )


def validate_scene(
    scene: Scene,
    *,
    atlas: TextureAtlas | None = None,
    policy: ValidationPolicy = ValidationPolicy(),
) -> ValidationReport:
    """Check world geometry and an optional atlas for a scene returned by the parser."""
    if not math.isfinite(policy.world_limit) or policy.world_limit <= 0:
        raise ValueError("The world limit must be finite and positive.")
    if policy.complexity_warning < 0:
        raise ValueError("The complexity warning threshold cannot be negative.")
    errors, warnings, cuboids = [], [], {}
    shape_count = 0
    for item in compile_transforms(scene):
        node = item.node
        bounds = item.bounds()
        points = (item.world_pivot,)
        if bounds is not None:
            shape_count += 1
            points += bounds
        if any(
            not math.isfinite(value) or abs(value) > policy.world_limit
            for point in points
            for value in point
        ):
            errors.append(
                Issue(
                    "world_bounds",
                    "World geometry or pivot exceeds the limit.",
                    (node.id,),
                )
            )
        elif isinstance(node, Cuboid):
            cuboids[node.id] = bounds
    if shape_count > policy.complexity_warning:
        warnings.append(
            Issue("complexity", f"Scene contains {shape_count} primitives.")
        )
    warnings.extend(_spatial_warnings(cuboids, policy))
    if atlas is not None:
        errors.extend(_atlas_issues(scene, atlas))
    return ValidationReport(tuple(errors), tuple(warnings))


def validate_source(
    source: str, *, policy: ValidationPolicy = ValidationPolicy()
) -> ValidationReport:
    """Return parser/link diagnostics or compiled world geometry diagnostics."""
    try:
        scene = parse_scene(source)
    except SceneError as error:
        return ValidationReport((Issue(error.code, str(error), span=error.span),))
    return validate_scene(scene, policy=policy)
