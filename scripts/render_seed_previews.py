"""Regenerate validated previews for the curated v0.1 seed manifest."""

import json
from pathlib import Path

from bbgen_compiler import parse_scene
from bbgen_compiler.materials import compile_atlas
from bbgen_renderer import Camera, render
from bbgen_validator import validate_scene

ROOT = Path(__file__).resolve().parents[1] / "examples" / "seeds"


def main():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    for asset in manifest["seeds"]:
        scene = parse_scene((ROOT / asset["source"]).read_text(encoding="utf-8"))
        report = validate_scene(scene, atlas=compile_atlas(scene))
        if not report.valid:
            raise ValueError(f"Invalid seed {asset['id']}: {report.errors}")
        target = ROOT / asset["preview"]
        target.parent.mkdir(parents=True, exist_ok=True)
        direction = tuple(asset.get("preview_direction", (1.0, 0.55, 1.4)))
        result = render(scene, size=(160, 141), camera=Camera(direction=direction))
        if not result.image.getbbox():
            raise ValueError(f"Empty preview for {asset['id']}.")
        result.image.save(target, compress_level=9)


if __name__ == "__main__":
    main()
