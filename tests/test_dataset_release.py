import hashlib
import json
from io import BytesIO

import pytest
from bbgen_dataset import AssetState, AssetStore, Provenance, RunVersions
from bbgen_dataset.release import freeze_release
from bbgen_reviewer import RUBRIC, submit_review
from PIL import Image


def test_freeze_prefers_higher_rated_duplicate_and_excludes_holdout(tmp_path):
    store = AssetStore(tmp_path / "assets")
    with BytesIO() as buffer:
        Image.new("RGB", (8, 8), "red").save(buffer, "PNG")
        png = buffer.getvalue()
    for name, family, score in (
        ("asset_a", "train_a", 2),
        ("asset_b", "train_b", 4),
        ("asset_c", "held_out", 4),
    ):
        record = store.create(
            asset_id=name,
            category="props",
            family=family,
            provenance=Provenance("fixture", "project-owned"),
            versions=RunVersions("rev", "0.1", "0.1", "prompt", "render"),
            artifacts={
                "prompt.txt": b"Make a cube.",
                "model.dsl": b"scene 0.1\ncuboid box size=1,1,1",
                "model.bbmodel": b"fixture",
                "validation.json": b'{"valid":true}',
                "renders/front.png": png,
                "textures/atlas.png": png,
            },
        )
        pending = store.update(record, state=AssetState.PENDING_REVIEW)
        submit_review(
            store,
            name,
            pending.version,
            pending.revision,
            decision="accept",
            reviewer="fixture",
            ratings=dict.fromkeys(RUBRIC, score),
            comment="",
        )
    benchmark = tmp_path / "benchmark.json"
    benchmark.write_text(
        json.dumps(
            {
                "split": "benchmark_validation",
                "cases": [{"family": "held_out", "prompt": "Make a desk."}],
            }
        )
    )
    system = tmp_path / "system.txt"
    system.write_text("DSL only.")
    destination = tmp_path / "v1"
    audit = freeze_release(store, destination, benchmark, system)
    assert audit["retained"] == 1
    assert [row["reason"] for row in audit["excluded"]] == [
        "exact_scene",
        "benchmark_overlap",
    ]
    manifest = json.loads((destination / "manifest.json").read_text())
    assert manifest["assets"][0]["asset_id"] == "asset_b"
    assert (
        json.loads((destination / "train.jsonl").read_text())["messages"][2]["role"]
        == "assistant"
    )
    for line in (destination / "SHA256SUMS").read_text().splitlines():
        digest, file = line.split("  ", 1)
        assert hashlib.sha256((destination / file).read_bytes()).hexdigest() == digest
    with pytest.raises(FileExistsError):
        freeze_release(store, destination, benchmark, system)
