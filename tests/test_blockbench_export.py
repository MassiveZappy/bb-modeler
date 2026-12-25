import base64
import json
from io import BytesIO
from pathlib import Path

from bbgen_blockbench_bridge import export_bbmodel
from bbgen_compiler import parse_scene
from bbgen_compiler.materials import compile_atlas
from PIL import Image

HINGE = Path(__file__).parent / "fixtures" / "dsl-v0.1" / "hinge.scene"


def test_blockbench_5_layout_preserves_rest_pivots_and_outliner():
    model = json.loads(export_bbmodel(parse_scene(HINGE.read_text()), name="hinge"))
    assert model["meta"] == {
        "format_version": "5.0",
        "model_format": "free",
        "box_uv": False,
    }
    group = model["groups"][0]
    elements = {element["name"]: element for element in model["elements"]}
    door, panel, sample = (elements[name] for name in ("door", "panel", "sample"))
    assert group["origin"] == [11, 0, 0]
    assert group["rotation"] == [0, 0, 90]
    assert door["type"] == "cube"
    assert door["origin"] == [11, 1, 0]
    assert door["from"] == [11, 0, -0.5]
    assert door["to"] == [15, 2, 0.5]
    assert door["rotation"] == [0, 90, 0]
    assert set(door["faces"]) == {"east", "west", "up", "down", "south", "north"}
    assert model["outliner"] == [
        {"uuid": group["uuid"], "isOpen": True, "children": [door["uuid"]]},
        panel["uuid"],
        sample["uuid"],
    ]


def test_quad_export_keeps_winding_uvs_and_embedded_atlas():
    scene = parse_scene(HINGE.read_text())
    atlas = compile_atlas(scene)
    model = json.loads(export_bbmodel(scene, name="hinge"))
    panel = next(element for element in model["elements"] if element["name"] == "panel")
    assert panel["type"] == "mesh"
    assert panel["vertices"] == {
        "v001": [-1, 2, 0],
        "v002": [-1, -2, 0],
        "v003": [1, -2, 0],
        "v004": [1, 2, 0],
    }
    face = panel["faces"]["front001"]
    assert face["vertices"] == ["v001", "v002", "v003", "v004"]
    expected_uv = next(face.rect for face in atlas.faces if face.node_id == "panel")
    assert [tuple(face["uv"][vertex]) for vertex in face["vertices"]] == list(
        expected_uv.corners()
    )
    assert face["texture"] == 0
    texture = model["textures"][0]
    assert texture["internal"]
    prefix, base64_data = texture["source"].split(",", 1)
    assert prefix == "data:image/png;base64"
    png = base64.b64decode(base64_data)
    assert png == atlas.png
    with Image.open(BytesIO(png)) as image:
        assert image.size == (
            model["resolution"]["width"],
            model["resolution"]["height"],
        )


def test_export_is_byte_stable_and_node_ids_survive_material_changes():
    source = HINGE.read_text()
    header, *records = source.splitlines()
    original = export_bbmodel(parse_scene(source), name="hinge")
    reordered = export_bbmodel(
        parse_scene("\n".join([header, *reversed(records)])), name="hinge"
    )
    assert original == reordered
    recolored = export_bbmodel(
        parse_scene(source.replace("#C46A39", "#336699")), name="hinge"
    )
    assert recolored != original
    assert json.loads(recolored)["outliner"] == json.loads(original)["outliner"]
