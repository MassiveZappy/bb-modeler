"""Read v0.1 line records into the canonical scene types."""

import math
import re
from dataclasses import asdict
from functools import cache
from importlib.resources import files

from lark import Lark, UnexpectedInput

from .scene import Cuboid, Group, Material, Plane, Scene, SourceSpan

SOURCE_LIMIT = 1_048_576
NODE_LIMIT = 4096
MATERIAL_LIMIT = 512
DEPTH_LIMIT = 64
NUMBER_LIMIT = 1_000_000
MIN_SIZE = 0.000001
ZERO = (0.0, 0.0, 0.0)
HEADER = re.compile(r"^[ \t]*scene[ \t]+([0-9]+\.[0-9]+)[ \t]*$")
START = SourceSpan(1, 1, 1, 1)


class SceneError(ValueError):
    """A deterministic source diagnostic with an inclusive start and exclusive end."""

    def __init__(self, code: str, message: str, span: SourceSpan):
        super().__init__(message)
        self.code = code
        self.span = span

    def as_dict(self) -> dict:
        return {"code": self.code, "message": str(self), "span": asdict(self.span)}


@cache
def _grammar():
    grammar = files(__package__).joinpath("scene-v0.1.lark").read_text(encoding="utf-8")
    return Lark(grammar, parser="lalr", propagate_positions=True)


def _span(position):
    return SourceSpan(
        position.line, position.column, position.end_line, position.end_column
    )


def _check_header(text):
    for line_number, line in enumerate(text.split("\n"), 1):
        line = line.removesuffix("\r")
        if not line.strip(" \t"):
            continue
        match = HEADER.fullmatch(line)
        if not match:
            raise SceneError(
                "invalid_header",
                "Expected 'scene 0.1'.",
                SourceSpan(line_number, 1, line_number, len(line) + 1),
            )
        if match[1] != Scene.version:
            raise SceneError(
                "unsupported_version",
                f"Unsupported scene version {match[1]}.",
                SourceSpan(
                    line_number, match.start(1) + 1, line_number, match.end(1) + 1
                ),
            )
        return
    raise SceneError("invalid_header", "Expected 'scene 0.1'.", START)


def _read_vector(tree, field):
    vector = tuple(float(component) for component in tree.children)
    if any(not math.isfinite(value) or abs(value) > NUMBER_LIMIT for value in vector):
        raise SceneError(
            "number_range",
            f"{field} has a component outside the allowed range.",
            _span(tree.meta),
        )
    if field == "size" and any(value < MIN_SIZE for value in vector):
        raise SceneError(
            "size_range",
            "Every size component must be at least 0.000001.",
            _span(tree.meta),
        )
    if field == "rotation_deg":
        vector = tuple((value % 360.0) % 360.0 for value in vector)
    return tuple(value if value else 0.0 for value in vector)


def _read_node(record, name):
    kind = str(record.data)
    values = {}
    spans = {}
    for field in record.children[1:]:
        key = {"size2_field": "size", "size3_field": "size"}.get(
            field.data, field.data.removesuffix("_field")
        )
        if key in values:
            raise SceneError(
                "duplicate_field", f"Duplicate field {key!r}.", _span(field.meta)
            )
        value = field.children[0]
        spans[key] = _span(value.meta if hasattr(value, "meta") else value)
        values[key] = (
            str(value) if key in {"parent", "material"} else _read_vector(value, key)
        )
    span = _span(record.meta)
    common = {
        "id": name,
        "parent": values.get("parent"),
        "translation": values.get("translation", ZERO),
        "pivot": values.get("pivot", ZERO),
        "rotation_deg": values.get("rotation_deg", ZERO),
        "span": span,
    }
    if kind == "group":
        return Group(**common), spans
    if "size" not in values:
        raise SceneError("missing_field", "A shape requires size.", span)
    shape = Cuboid if kind == "cuboid" else Plane
    return shape(
        **common,
        center=values.get("center", ZERO),
        size=values["size"],
        material=values.get("material"),
    ), spans


def _check_links(nodes, materials, link_spans):
    for node in nodes.values():
        spans = link_spans[node.id]
        if node.parent is not None and not isinstance(nodes.get(node.parent), Group):
            raise SceneError(
                "invalid_parent",
                f"Parent {node.parent!r} must name a group.",
                spans["parent"],
            )
        if isinstance(node, (Plane, Cuboid)) and node.material is not None:
            if node.material not in materials:
                raise SceneError(
                    "unknown_material",
                    f"Unknown material {node.material!r}.",
                    spans["material"],
                )
    for node in nodes.values():
        seen = {node.id}
        child = node
        while child.parent is not None:
            span = link_spans[child.id]["parent"]
            if child.parent in seen:
                raise SceneError(
                    "hierarchy_cycle", "Group hierarchy contains a cycle.", span
                )
            if len(seen) > DEPTH_LIMIT:
                raise SceneError(
                    "hierarchy_depth",
                    "Node exceeds maximum hierarchy depth.",
                    link_spans[node.id]["parent"],
                )
            seen.add(child.parent)
            child = nodes[child.parent]


def parse_scene(text: str) -> Scene:
    """Parse and validate one source document, or raise its first diagnostic."""
    if len(text) > SOURCE_LIMIT:
        raise SceneError("source_limit", "Source exceeds 1 MiB.", START)
    try:
        byte_count = len(text.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise SceneError(
            "invalid_encoding", "Expected UTF-8 source text.", START
        ) from error
    if byte_count > SOURCE_LIMIT:
        raise SceneError("source_limit", "Source exceeds 1 MiB.", START)
    _check_header(text)
    try:
        tree = _grammar().parse(text)
    except UnexpectedInput as error:
        line, column = error.line, error.column
        if line is None or line < 1 or column is None or column < 1:
            line = text.count("\n") + 1
            column = len(text.rsplit("\n", 1)[-1]) + 1
        at_end = getattr(getattr(error, "token", None), "type", "") == "$END"
        if at_end:
            line = text.count("\n") + 1
            column = len(text.rsplit("\n", 1)[-1]) + 1
        raise SceneError(
            "invalid_syntax",
            "Expected a v0.1 scene record or field.",
            SourceSpan(line, column, line, column if at_end else column + 1),
        ) from error
    materials, nodes, link_spans = {}, {}, {}
    for record in tree.children[1:]:
        token = record.children[0]
        name = str(token)
        is_material = record.data == "material"
        index = materials if is_material else nodes
        if name in index:
            raise SceneError("duplicate_id", f"Duplicate ID {name!r}.", _span(token))
        limit = MATERIAL_LIMIT if is_material else NODE_LIMIT
        if len(index) >= limit:
            raise SceneError(
                "record_limit", "Scene exceeds its record limit.", _span(record.meta)
            )
        if is_material:
            materials[name] = Material(
                name, str(record.children[1]).upper(), _span(record.meta)
            )
        else:
            nodes[name], link_spans[name] = _read_node(record, name)
    _check_links(nodes, materials, link_spans)
    return Scene(tuple(materials.values()), tuple(nodes.values()))
