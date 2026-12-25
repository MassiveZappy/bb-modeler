"""Render a batch of scenes with isolated, atomic per-asset output folders."""

import json
import re
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
from bbgen_compiler import Scene, SceneError, parse_scene
from bbgen_compiler.parser import SOURCE_LIMIT
from PIL import Image

from . import Camera, render

VIEWS = {
    "front": Camera(direction=(0, 0, 1)),
    "back": Camera(direction=(0, 0, -1)),
    "right": Camera(direction=(1, 0, 0)),
    "left": Camera(direction=(-1, 0, 0)),
    "top": Camera(direction=(0, 1, 0), up=(0, 0, -1)),
    "three-quarter": Camera(),
}
SAFE_STEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
MAX_BATCH = 100


def render_views(
    scene: Scene,
    output: Path,
    *,
    source_name: str,
    size: tuple[int, int] = (256, 256),
    backend: str = "cpu",
    perspective: bool = False,
    untextured: bool = False,
    silhouette: bool = False,
    depth: bool = False,
) -> None:
    """Render the standard views into a new, caller-staged directory."""
    output.mkdir()
    metadata = {
        "scene": source_name,
        "width": size[0],
        "height": size[1],
        "projection": "perspective" if perspective else "orthographic",
        "mode": "untextured" if untextured else "textured",
        "backend": backend,
        "views": {},
    }
    for view, base_camera in VIEWS.items():
        camera = replace(base_camera, perspective=perspective)
        render_result = render(
            scene,
            camera=camera,
            size=size,
            backend=backend,
            untextured=untextured,
        )
        filenames = {"image": f"{view}.png"}
        render_result.image.save(output / filenames["image"])
        if silhouette:
            filenames["silhouette"] = f"{view}-silhouette.png"
            render_result.image.getchannel("A").save(output / filenames["silhouette"])
        if depth:
            filenames["depth"] = f"{view}-depth.png"
            pixels = np.rint(np.clip(render_result.depth, 0, 1) * 65535).astype(
                np.uint16
            )
            Image.fromarray(pixels).save(output / filenames["depth"])
        metadata["views"][view] = {
            "direction": camera.direction,
            "up": camera.up,
            "renderer": render_result.renderer,
            **filenames,
        }
    (output / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )


def render_batch(
    sources: Sequence[Path],
    output: Path,
    *,
    size: tuple[int, int] = (256, 256),
    backend: str = "cpu",
    perspective: bool = False,
    untextured: bool = False,
    silhouette: bool = False,
    depth: bool = False,
) -> list[dict]:
    """Render each source to its own folder and return its completion or error record."""
    if not 1 <= len(sources) <= MAX_BATCH:
        raise ValueError(f"Provide between 1 and {MAX_BATCH} scenes per batch.")
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for source in sources:
        destination = output / source.stem
        try:
            if not SAFE_STEM.fullmatch(source.stem):
                raise ValueError(
                    "Use a unique filename stem of up to 80 letters, digits, or ._-."
                )
            if destination.exists() or destination.is_symlink():
                raise ValueError(
                    "The output folder for this filename stem already exists."
                )
            with source.open(encoding="utf-8") as stream:
                scene = parse_scene(stream.read(SOURCE_LIMIT + 1))

            with tempfile.TemporaryDirectory(
                prefix=".render-", dir=output
            ) as temporary:
                staged = Path(temporary) / "asset"
                render_views(
                    scene,
                    staged,
                    source_name=source.name,
                    size=size,
                    backend=backend,
                    perspective=perspective,
                    untextured=untextured,
                    silhouette=silhouette,
                    depth=depth,
                )
                staged.rename(destination)
            results.append(
                {
                    "source": str(source),
                    "status": "rendered",
                    "folder": str(destination),
                }
            )
        except SceneError as error:
            results.append(
                {
                    "source": str(source),
                    "status": "error",
                    "diagnostic": error.as_dict(),
                }
            )
        except (OSError, RuntimeError, ValueError) as error:
            results.append(
                {"source": str(source), "status": "error", "message": str(error)}
            )
    return results
