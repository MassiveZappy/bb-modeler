"""Deterministic headless image generation for editable scenes."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from bbgen_compiler.scene import Scene
from PIL import Image

from . import cpu, gpu
from .scene import Camera, render_data

__all__ = ["Camera", "RenderResult", "render"]


@dataclass(frozen=True, slots=True)
class RenderResult:
    image: Image.Image
    depth: np.ndarray
    renderer: str


def render(
    scene: Scene,
    *,
    camera: Camera = Camera(),
    size: tuple[int, int] = (256, 256),
    backend: str = "cpu",
    checker_colors: Mapping[str, str] | None = None,
    untextured: bool = False,
) -> RenderResult:
    """Render RGBA and normalized depth. Transparent pixels have depth 1."""
    if len(size) != 2 or any(
        type(dim) is not int or not 1 <= dim <= 1024 for dim in size
    ):
        raise ValueError("Render width and height must be integers between 1 and 1024.")
    if backend not in {"cpu", "gpu"}:
        raise ValueError("Render backend must be cpu or gpu.")
    vertices, atlas = render_data(scene, camera, size, checker_colors, untextured)
    if backend == "gpu":
        rgba, depth, renderer = gpu.rasterize(vertices, atlas, size)
    else:
        rgba, depth = cpu.rasterize(vertices, atlas, size)
        renderer = "NumPy CPU"
    return RenderResult(Image.fromarray(rgba), depth, renderer)
