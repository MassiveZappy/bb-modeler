"""Normalize syntax trial outputs to the M0.03 semantic records."""

import argparse
import json
import math
import re
from pathlib import Path

ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
TRANSFORMS = {"translation", "pivot", "rotation_deg"}
VECTORS = TRANSFORMS | {"center", "size"}
SHAPE_FIELDS = {"center", "size", "material"}
KINDS = {"group", "plane", "cuboid"}


class CandidateSyntaxError(ValueError):
    """The source did not match the candidate encoding."""


class CandidateSceneError(ValueError):
    """The decoded records did not satisfy the scene requirements."""


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise CandidateSyntaxError("Duplicate JSON object field")
    return result


def parse_lines(source):
    records = {"materials": [], "nodes": []}
    for number, line in enumerate(source.splitlines(), 1):
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0] == "material" and len(tokens) == 3:
            records["materials"].append({"id": tokens[1], "color": tokens[2]})
            continue
        if tokens[0] not in KINDS or len(tokens) < 2:
            raise CandidateSyntaxError(f"Line {number}: expected a material or node")
        kind, identifier, *fields = tokens
        node = {"kind": kind, "id": identifier}
        for field in fields:
            key, separator, value = field.partition("=")
            if not separator or not key or not value or key in node:
                raise CandidateSyntaxError(f"Line {number}: invalid or duplicate field")
            if key in VECTORS:
                components = value.split(",")
                if not all(NUMBER.fullmatch(component) for component in components):
                    raise CandidateSyntaxError(f"Line {number}: malformed vector {key}")
                node[key] = [float(component) for component in components]
            else:
                node[key] = value
        records["nodes"].append(node)
    return records


def canonicalize(records):
    if not isinstance(records, dict) or records.keys() != {"materials", "nodes"}:
        raise CandidateSceneError("Expected materials and nodes arrays")
    materials, nodes = records["materials"], records["nodes"]
    if not isinstance(materials, list) or not isinstance(nodes, list):
        raise CandidateSceneError("Expected materials and nodes arrays")
    material_index, node_index = {}, {}
    for material in materials:
        if not isinstance(material, dict) or material.keys() != {"id", "color"}:
            raise CandidateSceneError("Invalid material record")
        name = identifier(material["id"])
        color = material["color"]
        if (
            name in material_index
            or not isinstance(color, str)
            or not COLOR.fullmatch(color)
        ):
            raise CandidateSceneError(
                f"Duplicate material ID or invalid color for {name}"
            )
        material_index[name] = {"id": name, "color": color.upper()}
    for source in nodes:
        if not isinstance(source, dict):
            raise CandidateSceneError("Expected node record")
        name = identifier(source.get("id"))
        kind = source.get("kind")
        if not isinstance(kind, str) or kind not in KINDS or name in node_index:
            raise CandidateSceneError(f"Invalid kind or duplicate ID for {name}")
        allowed = {"id", "kind", "parent"} | TRANSFORMS
        if kind != "group":
            allowed |= SHAPE_FIELDS
        if source.keys() - allowed:
            raise CandidateSceneError(f"Unsupported fields for {name}")
        node = {"id": name, "kind": kind, "parent": optional_id(source.get("parent"))}
        for field in sorted(TRANSFORMS):
            node[field] = vector(source.get(field, [0, 0, 0]), 3, field)
        node["rotation_deg"] = [value % 360 for value in node["rotation_deg"]]
        if kind != "group":
            node["center"] = vector(source.get("center", [0, 0, 0]), 3, "center")
            node["size"] = vector(
                source.get("size"), 3 if kind == "cuboid" else 2, "size"
            )
            if any(component <= 0 for component in node["size"]):
                raise CandidateSceneError(f"Size must be positive for {name}")
            node["material"] = optional_id(source.get("material"))
            if node["material"] is not None and node["material"] not in material_index:
                raise CandidateSceneError(f"Unknown material for {name}")
        node_index[name] = node

    for name, node in node_index.items():
        visited = {name}
        parent = node["parent"]
        while parent is not None:
            if parent in visited:
                raise CandidateSceneError(f"Hierarchy cycle at {parent}")
            if parent not in node_index or node_index[parent]["kind"] != "group":
                raise CandidateSceneError(f"Parent {parent} must resolve to a group")
            visited.add(parent)
            parent = node_index[parent]["parent"]
    return {
        "materials": [material_index[name] for name in sorted(material_index)],
        "nodes": [node_index[name] for name in sorted(node_index)],
    }


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise CandidateSceneError("Invalid or missing ID")
    return value


def optional_id(value):
    return None if value is None else identifier(value)


def vector(values, length, field):
    if not isinstance(values, list) or len(values) != length:
        raise CandidateSceneError(f"{field} requires a vector of length {length}")
    try:
        valid = all(
            type(value) in (int, float) and math.isfinite(value) for value in values
        )
    except OverflowError:
        valid = False
    if not valid:
        raise CandidateSceneError(f"{field} requires finite numeric components")
    return values


def evaluate(source, encoding):
    try:
        records = (
            parse_lines(source)
            if encoding == "lines"
            else json.loads(source, object_pairs_hook=unique_object)
        )
    except (ValueError, RecursionError) as error:
        return {"status": "syntax_error", "error": str(error)}
    try:
        return {"status": "valid", "scene": canonicalize(records)}
    except CandidateSceneError as error:
        return {"status": "scene_error", "error": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("encoding", choices=["json", "lines"])
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    result = evaluate(args.source.read_text(), args.encoding)
    print(json.dumps(result, indent=2, allow_nan=False))
    return result["status"] != "valid"


if __name__ == "__main__":
    raise SystemExit(main())
