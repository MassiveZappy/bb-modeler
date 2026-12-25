import os
from pathlib import Path

import numpy as np
import pytest
from bbgen_compiler import parse_scene
from bbgen_renderer import Camera, render

FIXTURES = Path(__file__).parent / "fixtures" / "dsl-v0.1"
FRONT = Camera(direction=(0, 0, 1))


def test_asymmetric_front_view_depth_and_alpha():
    scene = parse_scene(
        "scene 0.1\nmaterial red #FF0000\nmaterial blue #0000FF\n"
        "cuboid left size=2,2,2 center=-2,0,0 material=red\n"
        "cuboid right size=2,2,2 center=2,0,0 material=blue\n"
        "plane occluded size=1,1 center=-2,0,-2 material=blue"
    )
    result = render(scene, camera=FRONT, size=(128, 64))
    image = np.asarray(result.image)
    assert image[32, 26, 0] > 200 and image[32, 26, 2] == 0
    assert image[32, 102, 2] > 200 and image[32, 102, 0] == 0
    assert tuple(image[0, 0]) == (0, 0, 0, 0)
    assert result.depth[0, 0] == 1
    assert result.depth[32, 26] < 1
    assert (
        result.image.tobytes()
        == render(scene, camera=FRONT, size=(128, 64)).image.tobytes()
    )


def test_checker_plane_uv_direction_front_and_back():
    scene = parse_scene(
        "scene 0.1\nmaterial red #FF0000\nmaterial blue #0000FF\n"
        "plane label size=4,4 material=red"
    )
    checker = {"red": "blue"}
    pixels = np.asarray(
        render(scene, size=(64, 64), camera=FRONT, checker_colors=checker).image
    )
    assert pixels[16, 16, 0] > 200 and pixels[16, 16, 2] == 0
    assert pixels[16, 48, 2] > 200 and pixels[16, 48, 0] == 0
    assert pixels[48, 16, 2] > 200 and pixels[48, 16, 0] == 0
    assert pixels[48, 48, 0] > 200 and pixels[48, 48, 2] == 0
    back = render(scene, size=(64, 64), camera=Camera(direction=(0, 0, -1)))
    assert not np.any(np.asarray(back.image)[:, :, 3])


def test_perspective_render_and_camera_limits():
    scene = parse_scene((FIXTURES / "hinge.scene").read_text())
    ortho = render(scene, size=(72, 96))
    perspective = render(scene, size=(72, 96), camera=Camera(perspective=True))
    assert perspective.image.getbbox()
    assert perspective.image.tobytes() != ortho.image.tobytes()
    with pytest.raises(ValueError, match="nonparallel"):
        render(scene, camera=Camera(direction=(0, 1, 0)))
    with pytest.raises(ValueError, match="between 1 and 1024"):
        render(scene, size=(4096, 1))


@pytest.mark.skipif(os.getenv("BBGEN_TEST_GPU") != "1", reason="Requires Linux EGL GPU")
@pytest.mark.parametrize("perspective", [False, True])
def test_linux_gpu_matches_cpu_with_small_edge_tolerance(perspective):
    scene = parse_scene((FIXTURES / "atlas-checker.scene").read_text())
    params = {
        "size": (193, 157),
        "camera": Camera(direction=(1, 0.65, 1), perspective=perspective),
        "checker_colors": {"coral": "yellow"},
    }
    software = render(scene, **params)
    hardware = render(scene, backend="gpu", **params)
    assert "RTX 3060" in hardware.renderer
    assert software.image.getbbox() and hardware.image.getbbox()
    cpu_pixels = np.asarray(software.image, dtype=int)
    gpu_pixels = np.asarray(hardware.image, dtype=int)
    delta = np.max(np.abs(cpu_pixels - gpu_pixels), axis=2)
    assert np.count_nonzero(delta > 1) <= delta.size * 0.01
    matching = (delta <= 1) & (cpu_pixels[:, :, 3] == 255)
    assert np.max(np.abs(software.depth[matching] - hardware.depth[matching])) < 5e-5
