import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

FIXTURES = Path(__file__).parent / "fixtures" / "dsl-v0.1"


def test_batch_cli_isolates_errors_and_outputs_stable_view_files(tmp_path):
    output = tmp_path / "renders"
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "bbgen_renderer",
            "--output",
            str(output),
            "--size",
            "48",
            "--untextured",
            "--silhouette",
            "--depth",
            str(FIXTURES / "plane_size.scene"),
            str(FIXTURES / "atlas-checker.scene"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 1
    invalid, valid = json.loads(process.stdout)
    assert invalid["diagnostic"]["code"] == "invalid_syntax"
    assert not (output / "plane_size").exists()
    folder = Path(valid["folder"])
    meta = json.loads((folder / "metadata.json").read_text())
    assert meta["mode"] == "untextured"
    assert set(meta["views"]) == {
        "front",
        "back",
        "right",
        "left",
        "top",
        "three-quarter",
    }
    assert len(list(folder.glob("*.png"))) == 18
    front = meta["views"]["front"]
    with (
        Image.open(folder / front["image"]) as image,
        Image.open(folder / front["depth"]) as depth,
        Image.open(folder / front["silhouette"]) as silhouette,
    ):
        rgba = np.asarray(image)
        assert rgba.shape == (48, 48, 4)
        assert np.array_equal(rgba[:, :, 3], np.asarray(silhouette))
        assert set(np.unique(np.asarray(silhouette))) == {0, 255}
        assert np.all(rgba[:, :, 0] == rgba[:, :, 1])
        depth_pixels = np.asarray(depth)
        assert np.all(depth_pixels[rgba[:, :, 3] == 0] == 65535)
        assert np.all(depth_pixels[rgba[:, :, 3] != 0] < 65535)
