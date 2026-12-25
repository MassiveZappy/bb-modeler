from io import BytesIO

import pytest
from bbgen_compiler import parse_scene
from bbgen_compiler.materials import CUBOID_FACES, UVRect, compile_atlas
from PIL import Image

RECORDS = [
    "material red #FF0000",
    "material blue #0000ff",
    "cuboid body size=4,2,2",
    "plane label size=2,1 material=red",
    "group case",
]


def test_solid_and_checker_pixels_match_half_open_face_uvs():
    scene = parse_scene("\n".join(["scene 0.1", *RECORDS]))
    atlas = compile_atlas(scene, checker_colors={"red": "blue"})
    assert (atlas.width, atlas.height) == (8, 4)
    assert [(face.node_id, face.face) for face in atlas.faces] == [
        *(("body", face) for face in CUBOID_FACES),
        ("label", "+z"),
    ]
    body, label = atlas.faces[0].rect, atlas.faces[-1].rect
    assert body == UVRect(1, 1, 3, 3)
    assert label == UVRect(5, 1, 7, 3)
    assert label.corners() == ((5, 1), (5, 3), (7, 3), (7, 1))

    with Image.open(BytesIO(atlas.png)) as image:
        assert image.format == "PNG"
        assert image.mode == "RGB"
        neutral = (176, 176, 176)
        assert all(
            image.getpixel((x, y)) == neutral for y in range(4) for x in range(4)
        )
        red, blue = (255, 0, 0), (0, 0, 255)
        assert [[image.getpixel((x, y)) for x in range(4, 8)] for y in range(4)] == [
            [red, red, blue, blue],
            [red, red, blue, blue],
            [blue, blue, red, red],
            [blue, blue, red, red],
        ]


def test_atlas_is_independent_of_declaration_order():
    original = parse_scene("\n".join(["scene 0.1", *RECORDS]))
    reordered = parse_scene("\n".join(["scene 0.1", *reversed(RECORDS)]))
    assert compile_atlas(original) == compile_atlas(reordered)


def test_empty_scene_has_a_valid_default_tile_and_no_face_assignments():
    atlas = compile_atlas(parse_scene("scene 0.1\ngroup assembly"))
    assert (atlas.width, atlas.height, atlas.faces) == (4, 4, ())
    with Image.open(BytesIO(atlas.png)) as image:
        assert image.getpixel((2, 2)) == (176, 176, 176)


def test_checker_requires_two_declared_colors():
    scene = parse_scene(
        "scene 0.1\nmaterial red #FF0000\nplane p size=1,1 material=red"
    )
    with pytest.raises(ValueError, match="Unknown checker material pair"):
        compile_atlas(scene, checker_colors={"red": "missing"})
