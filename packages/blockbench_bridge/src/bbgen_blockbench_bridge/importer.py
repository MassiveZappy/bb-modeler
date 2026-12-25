"""Read the editable, solid-color subset of Generic Model 5.0 projects."""

import base64
import binascii
import json
import math
import re
from io import BytesIO

from bbgen_compiler import SceneError, parse_scene
from bbgen_compiler.materials import DEFAULT_COLOR
from PIL import Image, UnidentifiedImageError

from .exporter import FACE_NAMES, ZERO

ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_PROJECT_CHARS = 16 * 1024 * 1024
MAX_TEXTURE_DIMENSION = 2048
MAX_DEPTH = 64


class BlockbenchImportError(ValueError):
    """The project is malformed or uses features outside the v0.1 subset."""


def _require(condition, message):
    if not condition:
        raise BlockbenchImportError(message)


def _vector(values, length):
    _require(isinstance(values, list) and len(values) == length, "Invalid vector.")
    _require(
        all(type(value) in (int, float) and math.isfinite(value) for value in values),
        "Components must be finite numbers.",
    )
    return tuple(float(value) for value in values)


def _subtract(left, right):
    return tuple(a - b for a, b in zip(left, right, strict=True))


def _format_vector(values):
    return ",".join(str(value if value else 0.0) for value in values)


def _atlas(project):
    textures = project["textures"]
    _require(len(textures) == 1, "Expected one embedded texture atlas.")
    texture = textures[0]
    prefix, _, payload = texture.get("source", "").partition(",")
    _require(prefix == "data:image/png;base64", "Expected an embedded PNG atlas.")
    try:
        png = base64.b64decode(payload, validate=True)
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            _require(
                1 <= image.width <= MAX_TEXTURE_DIMENSION
                and 1 <= image.height <= MAX_TEXTURE_DIMENSION,
                "Atlas exceeds the supported texture dimensions.",
            )
            _require(
                getattr(image, "n_frames", 1) == 1, "Animated textures are unsupported."
            )
            size = project["resolution"]
            _require(
                texture.get("uv_width", size["width"]) == image.width
                and texture.get("uv_height", size["height"]) == image.height,
                "Atlas UV dimensions must match its pixel dimensions.",
            )
            return image.convert("RGBA")
    except (
        binascii.Error,
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
    ) as error:
        raise BlockbenchImportError("Atlas is not a supported PNG image.") from error


class _AtlasSampler:
    def __init__(self, image):
        self.image = image
        self.colors = {}
        self.pixels_remaining = 4 * MAX_TEXTURE_DIMENSION**2

    def color(self, texture, bounds):
        _require(
            type(texture) is int and texture == 0,
            "Every face must use the embedded atlas.",
        )
        x0, y0, x1, y1 = _vector(bounds, 4)
        bounds = tuple(int(value) for value in (x0, y0, x1, y1))
        _require(
            bounds == (x0, y0, x1, y1)
            and 0 <= x0 < x1 <= self.image.width
            and 0 <= y0 < y1 <= self.image.height,
            "Face UVs must cover a pixel-aligned rectangle inside the atlas.",
        )
        if bounds not in self.colors:
            self.pixels_remaining -= (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
            _require(
                self.pixels_remaining >= 0, "Face UV sampling exceeds the import limit."
            )
            colors = self.image.crop(bounds).getcolors(1)
            _require(
                colors and colors[0][1][3] == 255,
                "Face textures must be a solid opaque color.",
            )
            self.colors[bounds] = "#%02X%02X%02X" % colors[0][1][:3]
        return self.colors[bounds]


def _cuboid(record, sampler, origin):
    _require(not record.get("box_uv", False), "Box UVs are unsupported.")
    _require(
        record.get("inflate", 0) == 0
        and not record.get("rescale", False)
        and record.get("stretch", [1, 1, 1]) == [1, 1, 1],
        "Inflated, rescaled, or stretched cuboids are unsupported.",
    )
    a = _subtract(_vector(record["from"], 3), origin)
    b = _subtract(_vector(record["to"], 3), origin)
    _require(
        all(lo < hi for lo, hi in zip(a, b, strict=True)), "Invalid cuboid extents."
    )
    center = tuple(lo + (hi - lo) / 2 for lo, hi in zip(a, b, strict=True))
    faces = record["faces"]
    _require(faces.keys() == set(FACE_NAMES.values()), "Expected six cuboid faces.")
    colors = {sampler.color(face["texture"], face["uv"]) for face in faces.values()}
    _require(len(colors) == 1, "All cuboid faces must have the same opaque color.")
    return center, _subtract(b, a), colors.pop()


def _plane(record, sampler):
    vertices, faces = record["vertices"], record["faces"]
    _require(
        len(vertices) == 4 and len(faces) == 1, "Only single-quad planes are supported."
    )
    face = next(iter(faces.values()))
    winding = face["vertices"]
    _require(
        len(winding) == 4 and set(winding) == set(vertices),
        "Quad must reference four distinct vertices.",
    )
    points = [_vector(vertices[key], 3) for key in winding]
    xs, ys, zs = zip(*points, strict=True)
    left, right, bottom, top = min(xs), max(xs), min(ys), max(ys)
    z = zs[0]
    expected = [(left, top, z), (left, bottom, z), (right, bottom, z), (right, top, z)]
    _require(
        left < right
        and bottom < top
        and any(points == expected[index:] + expected[:index] for index in range(4)),
        "Mesh must be an axis-aligned local XY rectangle with a +Z front face.",
    )
    uv = face["uv"]
    _require(set(uv) == set(vertices), "Quad must provide UVs for all four vertices.")
    us, vs = zip(*(_vector(uv[key], 2) for key in winding), strict=True)
    u0, v0, u1, v1 = min(us), min(vs), max(us), max(vs)
    _require(
        set(zip(us, vs, strict=True)) == {(u0, v0), (u1, v0), (u1, v1), (u0, v1)},
        "Quad UVs must cover a rectangle.",
    )
    color = sampler.color(face["texture"], [u0, v0, u1, v1])
    return (
        ((left + right) / 2, (bottom + top) / 2, z),
        (right - left, top - bottom),
        color,
    )


def _translate_project(project):
    meta = project["meta"]
    _require(
        meta["model_format"] == "free" and meta["format_version"] == "5.0",
        "Expected a Blockbench 5.0 Generic Model.",
    )
    _require(not meta.get("box_uv"), "Box UVs are unsupported.")
    _require(not project.get("animations"), "Animated projects are unsupported.")
    groups_and_elements = project["groups"] + project["elements"]
    _require(len(groups_and_elements) <= 4096, "Project exceeds the scene node limit.")
    records = {record["uuid"]: record for record in groups_and_elements}
    group_ids = {record["uuid"] for record in project["groups"]}
    names = [record["name"] for record in groups_and_elements]
    _require(len(records) == len(groups_and_elements), "Duplicate project node UUID.")
    _require(
        len(set(names)) == len(names) and all(ID.fullmatch(name) for name in names),
        "Element and group names must be unique DSL IDs.",
    )

    image = _atlas(project) if project["elements"] else None
    sampler = None if image is None else _AtlasSampler(image)
    visited, lines, palette = set(), {}, {}

    def walk(items, parent, parent_origin, depth):
        _require(depth <= MAX_DEPTH, "Project exceeds the scene hierarchy depth.")
        for entry in items:
            group = isinstance(entry, dict)
            identifier = entry["uuid"] if group else entry
            _require(
                identifier in records
                and identifier not in visited
                and group == (identifier in group_ids),
                "Outliner contains an invalid, duplicate, or misplaced node.",
            )
            visited.add(identifier)
            record = records[identifier]
            name = record["name"]
            _require(
                record.get("visibility", True)
                and record.get("export", True)
                and record.get("scale", [1, 1, 1]) == [1, 1, 1],
                "Hidden, excluded, or scaled nodes are unsupported.",
            )
            origin = _vector(record.get("origin", list(ZERO)), 3)
            rotation = _vector(record.get("rotation", list(ZERO)), 3)
            fields = [
                f"translation={_format_vector(_subtract(origin, parent_origin))}",
                f"rotation_deg={_format_vector(rotation)}",
            ]
            if parent is not None:
                fields.append(f"parent={parent}")
            if group:
                lines[name] = " ".join(("group", name, *fields))
                if entry["children"]:
                    walk(entry["children"], name, origin, depth + 1)
                continue
            kind = record["type"]
            if kind == "cube":
                center, size, color = _cuboid(record, sampler, origin)
                kind = "cuboid"
            elif kind == "mesh":
                center, size, color = _plane(record, sampler)
                kind = "plane"
            else:
                raise BlockbenchImportError(f"Unsupported element type {kind!r}.")
            fields += [
                f"center={_format_vector(center)}",
                f"size={_format_vector(size)}",
            ]
            if color != DEFAULT_COLOR:
                material = f"color_{color[1:].lower()}"
                palette[material] = color
                fields.append(f"material={material}")
            lines[name] = " ".join((kind, name, *fields))

    try:
        walk(project["outliner"], None, ZERO, 0)
    finally:
        if image is not None:
            image.close()
    _require(visited == records.keys(), "Outliner must contain every project node.")
    materials = [f"material {name} {color}" for name, color in sorted(palette.items())]
    return (
        "\n".join(["scene 0.1", *materials, *(lines[name] for name in sorted(lines))])
        + "\n"
    )


def import_bbmodel(source: str) -> str:
    """Return v0.1 source for a supported project, or raise a clear import error."""
    _require(len(source) <= MAX_PROJECT_CHARS, "Project exceeds the import size limit.")
    try:
        project = json.loads(source)
        result = _translate_project(project)
        parse_scene(result)
        return result
    except BlockbenchImportError:
        raise
    except (SceneError, json.JSONDecodeError) as error:
        raise BlockbenchImportError(
            f"Project cannot be represented as v0.1: {error}"
        ) from error
    except (
        AttributeError,
        IndexError,
        KeyError,
        OverflowError,
        RecursionError,
        TypeError,
    ) as error:
        raise BlockbenchImportError("Malformed Generic Model project.") from error
