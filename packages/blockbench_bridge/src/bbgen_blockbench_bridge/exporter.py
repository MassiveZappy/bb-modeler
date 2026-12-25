"""Serialize an editable Generic Model project for Blockbench 5."""

import base64
import json
from collections import defaultdict
from collections.abc import Mapping
from uuid import NAMESPACE_URL, uuid5

from bbgen_compiler.materials import UVRect, compile_atlas
from bbgen_compiler.scene import Cuboid, Group, Plane, Scene, Vec3

FACE_NAMES = {
    "+x": "east",
    "-x": "west",
    "+y": "up",
    "-y": "down",
    "+z": "south",
    "-z": "north",
}
ZERO = (0.0, 0.0, 0.0)


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _plane_data(node: Plane, uv: UVRect) -> dict:
    x, y, z = (
        center - pivot for center, pivot in zip(node.center, node.pivot, strict=True)
    )
    half_width, half_height = (size / 2 for size in node.size)
    vertices = {
        "v001": (x - half_width, y + half_height, z),
        "v002": (x - half_width, y - half_height, z),
        "v003": (x + half_width, y - half_height, z),
        "v004": (x + half_width, y + half_height, z),
    }
    return {
        "type": "mesh",
        "vertices": vertices,
        "faces": {
            "front001": {
                "vertices": list(vertices),
                "uv": dict(zip(vertices, uv.corners(), strict=True)),
                "texture": 0,
            }
        },
    }


def export_bbmodel(
    scene: Scene,
    *,
    name: str,
    checker_colors: Mapping[str, str] | None = None,
) -> str:
    """Return deterministic project JSON with the atlas embedded as PNG."""
    atlas = compile_atlas(scene, checker_colors=checker_colors)
    node_faces = defaultdict(dict)
    for face in atlas.faces:
        node_faces[face.node_id][face.face] = face.rect

    namespace = uuid5(NAMESPACE_URL, f"bbgen:bbmodel:{name}")
    ids = {node.id: str(uuid5(namespace, f"node:{node.id}")) for node in scene.nodes}
    nodes = {node.id: node for node in scene.nodes}
    rest_frames = {}
    children = defaultdict(list)
    for node in sorted(scene.nodes, key=lambda value: value.id):
        children[node.parent].append(node.id)

    def rest_frame(identifier):
        if identifier not in rest_frames:
            node = nodes[identifier]
            parent = ZERO if node.parent is None else rest_frame(node.parent)
            rest_frames[identifier] = _add(parent, node.translation)
        return rest_frames[identifier]

    def outliner(parent):
        return [
            {"uuid": ids[child], "isOpen": True, "children": outliner(child)}
            if isinstance(nodes[child], Group)
            else ids[child]
            for child in children[parent]
        ]

    groups, elements = [], []
    for identifier in sorted(nodes):
        node = nodes[identifier]
        rest = rest_frame(identifier)
        shared = {
            "name": identifier,
            "uuid": ids[identifier],
            "origin": _add(rest, node.pivot),
            "rotation": [
                angle if angle <= 180 else angle - 360 for angle in node.rotation_deg
            ],
        }
        if isinstance(node, Group):
            groups.append(shared)
        elif isinstance(node, Cuboid):
            center = _add(rest, node.center)
            half_size = tuple(size / 2 for size in node.size)
            elements.append(
                shared
                | {
                    "type": "cube",
                    "from": [v - h for v, h in zip(center, half_size, strict=True)],
                    "to": [v + h for v, h in zip(center, half_size, strict=True)],
                    "box_uv": False,
                    "autouv": 0,
                    "faces": {
                        FACE_NAMES[face]: {
                            "uv": [rect.left, rect.top, rect.right, rect.bottom],
                            "texture": 0,
                        }
                        for face, rect in node_faces[identifier].items()
                    },
                }
            )
        else:
            elements.append(shared | _plane_data(node, node_faces[identifier]["+z"]))

    model = {
        "meta": {"format_version": "5.0", "model_format": "free", "box_uv": False},
        "name": name,
        "resolution": {"width": atlas.width, "height": atlas.height},
        "elements": elements,
        "groups": groups,
        "outliner": outliner(None),
        "textures": [
            {
                "id": "0",
                "name": "atlas.png",
                "uuid": str(uuid5(namespace, "texture:atlas")),
                "width": atlas.width,
                "height": atlas.height,
                "uv_width": atlas.width,
                "uv_height": atlas.height,
                "internal": True,
                "saved": True,
                "visible": True,
                "source": "data:image/png;base64,"
                + base64.b64encode(atlas.png).decode("ascii"),
            }
        ],
    }
    return json.dumps(model, allow_nan=False, indent=2) + "\n"
