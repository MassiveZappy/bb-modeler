"""Build deterministic pixel atlases and per-face UV assignments."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from math import isqrt

from PIL import Image, ImageColor

from .scene import Cuboid, Plane, Scene

type RGB = tuple[int, int, int]

DEFAULT_COLOR = "#B0B0B0"
CUBOID_FACES = ("+x", "-x", "+y", "-y", "+z", "-z")
PLANE_FACES = ("+z",)
INTERIOR = 2
GUTTER = 1
STRIDE = INTERIOR + 2 * GUTTER


@dataclass(frozen=True, slots=True)
class UVRect:
    """Half-open pixel bounds in the top-left atlas coordinate system."""

    left: int
    top: int
    right: int
    bottom: int

    def corners(self) -> tuple[tuple[int, int], ...]:
        """Return top-left, bottom-left, bottom-right, top-right UVs."""
        return (
            (self.left, self.top),
            (self.left, self.bottom),
            (self.right, self.bottom),
            (self.right, self.top),
        )


@dataclass(frozen=True, slots=True)
class FaceUV:
    node_id: str
    face: str
    rect: UVRect


@dataclass(frozen=True, slots=True)
class TextureAtlas:
    width: int
    height: int
    png: bytes
    faces: tuple[FaceUV, ...]


def _tile(base: RGB, alternate: RGB) -> Image.Image:
    colors = (base, alternate)
    # Clamp to the nearest interior texel for a one-pixel sampling gutter.
    interior_index = (0, 0, 1, 1)
    pixels = [
        colors[(x + y) % INTERIOR] for y in interior_index for x in interior_index
    ]
    tile = Image.new("RGB", (STRIDE, STRIDE))
    tile.putdata(pixels)
    return tile


def compile_atlas(
    scene: Scene, *, checker_colors: Mapping[str, str] | None = None
) -> TextureAtlas:
    """Pack used materials. Optional checkers map a material ID to a second color's ID."""
    colors = {
        material.id: ImageColor.getrgb(material.color) for material in scene.materials
    }
    checkers = {} if checker_colors is None else checker_colors
    for base, alternate in checkers.items():
        if base not in colors or alternate not in colors:
            raise ValueError(f"Unknown checker material pair {base!r}, {alternate!r}.")

    shapes = sorted(
        (node for node in scene.nodes if isinstance(node, (Cuboid, Plane))),
        key=lambda node: node.id,
    )
    used = sorted(
        {node.material for node in shapes}, key=lambda material: material or ""
    )
    if not used:
        used = [None]
    default = ImageColor.getrgb(DEFAULT_COLOR)
    columns = isqrt(len(used) - 1) + 1
    rows = (len(used) + columns - 1) // columns
    image = Image.new("RGB", (columns * STRIDE, rows * STRIDE))
    rectangles = {}
    for index, material in enumerate(used):
        top, left = (value * STRIDE for value in divmod(index, columns))
        base = default if material is None else colors[material]
        alternate = colors[checkers[material]] if material in checkers else base
        image.paste(_tile(base, alternate), (left, top))
        rectangles[material] = UVRect(
            left + GUTTER,
            top + GUTTER,
            left + GUTTER + INTERIOR,
            top + GUTTER + INTERIOR,
        )

    faces = tuple(
        FaceUV(node.id, face, rectangles[node.material])
        for node in shapes
        for face in (CUBOID_FACES if isinstance(node, Cuboid) else PLANE_FACES)
    )
    output = BytesIO()
    image.save(output, format="PNG", compress_level=9)
    return TextureAtlas(image.width, image.height, output.getvalue(), faces)
