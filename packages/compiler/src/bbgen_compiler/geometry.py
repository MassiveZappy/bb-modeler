"""Compile a local scene into world-space rigid transforms and bounds."""

import math
from dataclasses import dataclass
from itertools import product

from .scene import Cuboid, Plane, Scene, SceneNode, Vec3

type Rotation = tuple[Vec3, Vec3, Vec3]


def _dot(left: Vec3, right: Vec3) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def _rotate(matrix: Rotation, point: Vec3) -> Vec3:
    return (_dot(matrix[0], point), _dot(matrix[1], point), _dot(matrix[2], point))


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _sincos(angle: float) -> tuple[float, float]:
    if angle in (0, 90, 180, 270):
        return ((0.0, 1.0), (1.0, 0.0), (0.0, -1.0), (-1.0, 0.0))[int(angle) // 90]
    radians = math.radians(angle)
    return math.sin(radians), math.cos(radians)


@dataclass(frozen=True, slots=True)
class Transform:
    rotation: Rotation
    offset: Vec3

    def direction(self, vector: Vec3) -> Vec3:
        return _rotate(self.rotation, vector)

    def point(self, point: Vec3) -> Vec3:
        return _add(self.direction(point), self.offset)

    def compose(self, child: "Transform") -> "Transform":
        columns = tuple(zip(*child.rotation, strict=True))
        rows = tuple(
            tuple(_dot(row, column) for column in columns) for row in self.rotation
        )
        return Transform(rows, self.point(child.offset))

    @classmethod
    def local(cls, node: SceneNode) -> "Transform":
        sx, cx = _sincos(node.rotation_deg[0])
        sy, cy = _sincos(node.rotation_deg[1])
        sz, cz = _sincos(node.rotation_deg[2])
        rotation = (
            (cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
            (-sy, cy * sx, cy * cx),
        )
        offset = _add(node.translation, _sub(node.pivot, _rotate(rotation, node.pivot)))
        return cls(rotation, offset)


@dataclass(frozen=True, slots=True)
class CompiledNode:
    node: SceneNode
    transform: Transform

    @property
    def world_pivot(self) -> Vec3:
        return self.transform.point(self.node.pivot)

    def world_corners(self) -> tuple[Vec3, ...]:
        if isinstance(self.node, Cuboid):
            hx, hy, hz = (size / 2 for size in self.node.size)
            offsets = product((-hx, hx), (-hy, hy), (-hz, hz))
        elif isinstance(self.node, Plane):
            hx, hy = (size / 2 for size in self.node.size)
            offsets = ((-hx, hy, 0.0), (-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0))
        else:
            return ()
        return tuple(
            self.transform.point(_add(self.node.center, offset)) for offset in offsets
        )

    def bounds(self) -> tuple[Vec3, Vec3] | None:
        corners = self.world_corners()
        if not corners:
            return None
        xs, ys, zs = zip(*corners, strict=True)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def compile_transforms(scene: Scene) -> tuple[CompiledNode, ...]:
    """Return nodes in canonical ID order while retaining their local records."""
    nodes = {node.id: node for node in scene.nodes}
    transforms = {}

    def resolve(identifier):
        if identifier not in transforms:
            node = nodes[identifier]
            transform = Transform.local(node)
            if node.parent is not None:
                transform = resolve(node.parent).compose(transform)
            transforms[identifier] = transform
        return transforms[identifier]

    return tuple(CompiledNode(nodes[name], resolve(name)) for name in sorted(nodes))
