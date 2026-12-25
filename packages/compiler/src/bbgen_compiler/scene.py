"""Typed, source-located scene records."""

import json
from dataclasses import dataclass, fields
from typing import ClassVar

type Vec2 = tuple[float, float]
type Vec3 = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class SourceSpan:
    line: int
    column: int
    end_line: int
    end_column: int


@dataclass(frozen=True, slots=True)
class Material:
    id: str
    color: str
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    parent: str | None
    translation: Vec3
    pivot: Vec3
    rotation_deg: Vec3
    span: SourceSpan
    kind: ClassVar[str]


@dataclass(frozen=True, slots=True)
class Group(Node):
    kind = "group"


@dataclass(frozen=True, slots=True)
class Cuboid(Node):
    center: Vec3
    size: Vec3
    material: str | None
    kind = "cuboid"


@dataclass(frozen=True, slots=True)
class Plane(Node):
    center: Vec3
    size: Vec2
    material: str | None
    kind = "plane"


type SceneNode = Group | Cuboid | Plane


@dataclass(frozen=True, slots=True)
class Scene:
    materials: tuple[Material, ...]
    nodes: tuple[SceneNode, ...]
    version: ClassVar[str] = "0.1"

    def to_canonical_json(self) -> str:
        """Serialize the semantic record without source spans."""
        data = {
            "version": self.version,
            "materials": [
                {"id": material.id, "color": material.color}
                for material in sorted(self.materials, key=lambda material: material.id)
            ],
            "nodes": [
                {"kind": node.kind}
                | {
                    field.name: getattr(node, field.name)
                    for field in fields(node)
                    if field.name != "span"
                }
                for node in sorted(self.nodes, key=lambda node: node.id)
            ],
        }
        return (
            json.dumps(
                data,
                allow_nan=False,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        )
