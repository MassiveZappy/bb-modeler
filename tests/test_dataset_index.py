from io import BytesIO

import pytest
from bbgen_dataset import (
    AssetState,
    AssetStore,
    DatasetIndex,
    Provenance,
    RunVersions,
    SplitConflictError,
)
from PIL import Image


def preview(ascending=True, offset=0):
    image = Image.new("RGB", (9, 8))
    shades = [index * 20 + offset for index in range(9)]
    if not ascending:
        shades.reverse()
    image.putdata([(shade, shade, shade) for shade in shades] * 8)
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def accepted(store, name, family, *, size=1, image=None, category="props"):
    png = preview() if image is None else image
    draft = store.create(
        asset_id=name,
        category=category,
        family=family,
        provenance=Provenance("test fixture", "project-owned"),
        versions=RunVersions("git", "0.1", "0.1", "prompt", "render"),
        artifacts={
            "prompt.txt": b"Build a cube.",
            "model.dsl": f"scene 0.1\ncuboid block size={size},1,1".encode(),
            "model.bbmodel": b"fixture",
            "textures/atlas.png": png,
            "renders/front.png": png,
            "validation.json": b'{"valid":true}',
        },
    )
    pending = store.update(draft, state=AssetState.PENDING_REVIEW)
    return store.update(
        pending,
        state=AssetState.ACCEPTED,
        artifacts={"review.json": b'{"accepted":true}'},
    )


def test_index_marks_exact_and_near_duplicates(tmp_path):
    store = AssetStore(tmp_path)
    index = DatasetIndex(store)
    first = accepted(store, "asset_first", "family_one")
    duplicate = accepted(store, "asset_duplicate", "family_two")
    near = accepted(
        store, "asset_near", "family_three", size=2, image=preview(offset=15)
    )
    assert not index.register(first.asset_id, first.version, "train")
    assert (
        index.register(duplicate.asset_id, duplicate.version, "train")[0].kind
        == "exact_scene"
    )
    with pytest.raises(SplitConflictError, match="near_preview"):
        index.register(near.asset_id, near.version, "test")
    matches = index.register(near.asset_id, near.version, "train")
    assert [(match.kind, match.distance) for match in matches] == [
        ("near_preview", 0)
    ] * 2
    assert index.duplicates(near.asset_id, near.version) == matches


def test_family_cannot_leak_and_exports_filter_by_category(tmp_path):
    store = AssetStore(tmp_path)
    index = DatasetIndex(store)
    index.reserve_family("held_out", "test")
    a = accepted(store, "asset_a", "held_out")
    b = accepted(
        store, "asset_b", "held_out", size=2, image=preview(False), category="creature"
    )
    index.register(a.asset_id, a.version, "test")
    with pytest.raises(SplitConflictError, match="reserved for test"):
        index.register(b.asset_id, b.version, "train")
    index.register(b.asset_id, b.version, "test")
    assert [
        entry["record"]["asset_id"] for entry in index.export_manifest("test")["assets"]
    ] == [
        "asset_a",
        "asset_b",
    ]
    assert index.export_manifest("train")["assets"] == []
    filtered = index.export_manifest("test", category="creature")
    assert [entry["record"]["asset_id"] for entry in filtered["assets"]] == ["asset_b"]
