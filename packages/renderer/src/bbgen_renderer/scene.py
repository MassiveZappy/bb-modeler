"""Translate compiled primitives into shared renderer vertex data."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO

import numpy as np
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.materials import compile_atlas
from bbgen_compiler.scene import Cuboid, Group, Scene, Vec3
from PIL import Image

# Each signed index represents an axis and direction. The order is normal, U, V.
FACE_AXES = {
    "+x": (1, -3, -2),
    "-x": (-1, 3, -2),
    "+y": (2, 1, 3),
    "-y": (-2, 1, -3),
    "+z": (3, 1, -2),
    "-z": (-3, -1, -2),
}
CORNER_SIGNS = ((-1, -1), (-1, 1), (1, 1), (1, -1))
TRIANGLES = (0, 1, 2, 0, 2, 3)
LIGHT = np.array((1.0, 2.0, 3.0)) / np.sqrt(14.0)


@dataclass(frozen=True, slots=True)
class Camera:
    """View direction points from the target toward the camera."""

    direction: Vec3 = (1.0, 0.65, 1.0)
    up: Vec3 = (0.0, 1.0, 0.0)
    perspective: bool = False

    def project(self, world: np.ndarray, size: tuple[int, int]) -> np.ndarray:
        direction = _unit(self.direction)
        up = _unit(self.up)
        right = _unit(np.cross(up, direction))
        up = np.cross(direction, right)
        if not len(world):
            return np.empty((0, 4), dtype=np.float32)
        center = (world.min(axis=0) + world.max(axis=0)) / 2
        relative = world - center
        x, y, toward = relative @ right, relative @ up, relative @ direction
        radius = max(0.01, np.linalg.norm(relative, axis=1).max())
        aspect = size[0] / size[1]
        if self.perspective:
            tan_y = np.tan(np.deg2rad(22.5))
            tan_x = tan_y * aspect
            angle = np.arctan(min(tan_x, tan_y))
            distance = 1.15 * radius / np.sin(angle)
            near, far = distance - 1.05 * radius, distance + 1.05 * radius
            depth = distance - toward
            clip_z = ((far + near) * depth - 2 * near * far) / (far - near)
            clip = np.column_stack((x / tan_x, y / tan_y, clip_z, depth))
        else:
            half_y = max(np.max(np.abs(y)), np.max(np.abs(x)) / aspect, 0.01) * 1.12
            clip = np.column_stack(
                (
                    x / (half_y * aspect),
                    y / half_y,
                    -toward / (1.05 * radius),
                    np.ones_like(x),
                )
            )
        return clip.astype(np.float32)


def _unit(vector) -> np.ndarray:
    value = np.asarray(vector, dtype=np.float64)
    magnitude = np.linalg.norm(value)
    if value.shape != (3,) or not np.isfinite(magnitude) or magnitude < 1e-9:
        raise ValueError("Camera vectors must be finite, nonzero, and nonparallel.")
    return value / magnitude


def render_data(
    scene: Scene,
    camera: Camera,
    size: tuple[int, int],
    checker_colors: Mapping[str, str] | None,
    untextured: bool,
) -> tuple[np.ndarray, np.ndarray]:
    atlas = compile_atlas(scene, checker_colors=checker_colors)
    with Image.open(BytesIO(atlas.png)) as image:
        pixels = np.asarray(image.convert("RGB"))
    if untextured:
        pixels = np.full_like(pixels, 176)
    world, attributes = [], []
    assignments = {(face.node_id, face.face): face.rect for face in atlas.faces}
    for item in compile_transforms(scene):
        node = item.node
        if isinstance(node, Group):
            continue
        half = np.asarray(node.size + (() if isinstance(node, Cuboid) else (0.0,))) / 2
        faces = FACE_AXES if isinstance(node, Cuboid) else ("+z",)
        for face in faces:
            normal, u, v = (
                np.eye(3)[abs(axis) - 1] * np.sign(axis) for axis in FACE_AXES[face]
            )
            rect = assignments[node.id, face]
            uv = np.asarray(rect.corners()) / (atlas.width, atlas.height)
            corners = [
                item.transform.point(
                    tuple(node.center + (normal + su * u + sv * v) * half)
                )
                for su, sv in CORNER_SIGNS
            ]
            shade = 0.7 + 0.3 * max(
                0, np.dot(item.transform.direction(tuple(normal)), LIGHT)
            )
            world.extend(corners[index] for index in TRIANGLES)
            attributes.extend((*uv[index], shade) for index in TRIANGLES)
    clip = camera.project(np.asarray(world), size)
    return np.column_stack(
        (clip, np.asarray(attributes, dtype=np.float32).reshape(-1, 3))
    ), pixels
