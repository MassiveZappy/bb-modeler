"""Queue a balanced selection of authored seeds for human approval."""

import argparse
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from bbgen_blockbench_bridge import export_bbmodel
from bbgen_compiler import parse_scene
from bbgen_compiler.materials import compile_atlas
from bbgen_dataset import AssetState, AssetStore, Provenance, RunVersions
from bbgen_renderer.batch import render_views
from bbgen_validator import validate_scene

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--per-category", type=int, default=3, choices=range(1, 7))
    args = parser.parse_args()
    store = AssetStore(args.assets)
    root = ROOT / "examples" / "seeds"
    entries = json.loads((root / "manifest.json").read_text())["seeds"]
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    counts = Counter()
    pending = []
    for seed in entries:
        category = seed["category"]
        if counts[category] >= args.per_category:
            continue
        counts[category] += 1
        asset = "review_seed_" + seed["id"]
        try:
            record = store.get(asset)
        except KeyError:
            record = store.create(
                asset_id=asset,
                category=category,
                family=seed["family"],
                provenance=Provenance(
                    f"Repository-authored seed {seed['source']}", "project-owned"
                ),
                versions=RunVersions(
                    revision, "0.1", "0.1", "curated-seeds-v0.1", "preview-v0.1"
                ),
                artifacts={"prompt.txt": seed["prompt"].encode()},
            )
        if record.state is AssetState.DRAFT:
            source = (root / seed["source"]).read_text()
            scene = parse_scene(source)
            atlas = compile_atlas(scene)
            report = validate_scene(scene, atlas=atlas).to_dict()
            if not report["valid"]:
                raise ValueError(f"Seed failed validation: {asset}")
            with tempfile.TemporaryDirectory() as temporary:
                views = Path(temporary) / "views"
                render_views(scene, views, source_name=seed["source"], size=(192, 192))
                artifacts = {
                    f"renders/{path.name}": path.read_bytes()
                    for path in views.iterdir()
                }
            record = store.update(
                record,
                state=AssetState.PENDING_REVIEW,
                event="curated_seed_submitted",
                artifacts=artifacts
                | {
                    "model.dsl": source.encode(),
                    "model.bbmodel": export_bbmodel(scene, name=asset).encode(),
                    "textures/atlas.png": atlas.png,
                    "validation.json": json.dumps(report).encode(),
                },
            )
        if record.state is AssetState.PENDING_REVIEW:
            pending.append(asset)
    print(
        json.dumps(
            {"pending_review": pending, "selected_by_category": counts}, indent=2
        )
    )


if __name__ == "__main__":
    main()
