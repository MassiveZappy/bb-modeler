from concurrent.futures import ThreadPoolExecutor

import pytest
from bbgen_dataset import (
    AssetConflictError,
    AssetIntegrityError,
    AssetState,
    AssetStore,
    Provenance,
    RunVersions,
)

VERSIONS = RunVersions("commit-a", "0.1", "0.1", "prompt-a", "render-a")
ARTIFACTS = {
    "prompt.txt": b"A cube.",
    "model.dsl": b"scene 0.1\ncuboid block size=1,1,1",
    "model.bbmodel": b"project",
    "validation.json": b'{"valid":true}',
    "renders/front.png": b"illustrative render bytes",
    "textures/atlas.png": b"illustrative atlas bytes",
}


def create(store, **options):
    configuration = {
        "category": "props",
        "family": "cube_family",
        "provenance": Provenance("original seed", "project-owned"),
        "versions": VERSIONS,
        "artifacts": ARTIFACTS,
    }
    return store.create(**(configuration | options))


def test_acceptance_is_immutable_and_fork_preserves_old_bytes(tmp_path):
    store = AssetStore(tmp_path)
    draft = create(store, asset_id="asset_example")
    pending = store.update(draft, state=AssetState.PENDING_REVIEW)
    accepted = store.update(
        pending,
        state=AssetState.ACCEPTED,
        artifacts={"review.json": b'{"accepted":true}'},
    )
    assert store.get("asset_example", 1) == accepted
    with pytest.raises(AssetConflictError, match="disallowed"):
        store.update(accepted, artifacts={"prompt.txt": b"changed"})

    sibling = store.fork(accepted)
    assert (sibling.asset_id, sibling.version, sibling.parent_version) == (
        "asset_example",
        2,
        1,
    )
    assert "review.json" not in sibling.artifacts
    revised = store.update(sibling, artifacts={"prompt.txt": b"A blue cube."})
    assert store.read_artifact(revised, "prompt.txt") == b"A blue cube."
    assert (
        store.read_artifact(store.get("asset_example", 1), "prompt.txt")
        == ARTIFACTS["prompt.txt"]
    )
    assert len(accepted.history) == 3


def test_failed_transition_or_artifact_write_publishes_no_metadata(tmp_path):
    store = AssetStore(tmp_path)
    draft = create(store, artifacts={"prompt.txt": b"An incomplete asset."})
    with pytest.raises(ValueError, match="Missing review artifacts"):
        store.update(draft, state=AssetState.PENDING_REVIEW)
    with pytest.raises(ValueError, match="Invalid artifact name"):
        store.update(draft, artifacts={"model.dsl": b"candidate", "../outside": b"bad"})
    assert store.get(draft.asset_id) == draft
    assert not (tmp_path.parent / "outside").exists()


def test_optimistic_update_rejects_concurrent_stale_revisions(tmp_path):
    store = AssetStore(tmp_path)
    draft = create(store)

    def update(index):
        try:
            return store.update(
                draft, artifacts={"prompt.txt": f"updated {index}".encode()}
            )
        except AssetConflictError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(update, range(2)))
    successful = [record for record in outcomes if record is not None]
    assert len(successful) == 1
    assert store.get(draft.asset_id) == successful[0]
    assert successful[0].revision == 2


def test_artifacts_are_content_addressed_and_corruption_is_reported(tmp_path):
    store = AssetStore(tmp_path)
    first, second = create(store), create(store)
    artifact = first.artifacts["model.dsl"]
    assert second.artifacts["model.dsl"] == artifact
    assert store.read_artifact(first, "model.dsl") == ARTIFACTS["model.dsl"]
    path = tmp_path / "blobs" / artifact.sha256[:2] / artifact.sha256
    path.write_bytes(b"damaged")
    with pytest.raises(AssetIntegrityError, match="digest"):
        store.read_artifact(first, "model.dsl")
