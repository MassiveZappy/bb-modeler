import json

import pytest
from bbgen_dataset import (
    AssetConflictError,
    AssetState,
    AssetStore,
    Provenance,
    RunVersions,
)
from bbgen_reviewer import RUBRIC, submit_review
from bbgen_reviewer.dashboard import candidate_page, queue_page


def pending(store, name):
    draft = store.create(
        asset_id=name,
        category="props",
        family="factory_candidate",
        provenance=Provenance("fixture", "project-owned"),
        versions=RunVersions("commit", "0.1", "0.1", "prompt", "preview"),
        artifacts={
            "prompt.txt": b"<script>unsafe()</script>",
            "model.dsl": b"scene 0.1",
            "model.bbmodel": b"fixture",
            "validation.json": b'{"valid":true}',
            "textures/atlas.png": b"atlas",
            "renders/front.png": b"front",
            "renders/three-quarter.png": b"angle",
        },
    )
    return store.update(draft, state=AssetState.PENDING_REVIEW)


def test_review_requires_scores_on_accept_and_preserves_an_audit_record(tmp_path):
    store = AssetStore(tmp_path)
    item = pending(store, "asset_candidate")
    args = (store, item.asset_id, item.version, item.revision)
    with pytest.raises(ValueError, match="all six"):
        submit_review(
            *args, decision="accept", reviewer="tester", ratings={}, comment=""
        )
    scores = {key: 3 for key in RUBRIC}
    accepted = submit_review(
        *args,
        decision="accept",
        reviewer="tester",
        ratings=scores,
        comment="Looks good.",
    )
    assert accepted.state is AssetState.ACCEPTED
    assert store.list_current(state=AssetState.PENDING_REVIEW) == []
    review = json.loads(store.read_artifact(accepted, "review.json"))
    assert (review["reviewer"], review["ratings"], review["decision"]) == (
        "tester",
        scores,
        "accept",
    )
    assert accepted.history[-1].action == "human_review"
    with pytest.raises(AssetConflictError):
        submit_review(
            *args, decision="reject", reviewer="tester", ratings={}, comment="Too late."
        )


@pytest.mark.parametrize(
    ("decision", "state"),
    [("reject", AssetState.REJECTED), ("repair", AssetState.REPAIR_REQUESTED)],
)
def test_negative_decisions_require_a_reason(tmp_path, decision, state):
    store = AssetStore(tmp_path)
    item = pending(store, "asset_candidate")
    args = (store, item.asset_id, item.version, item.revision)
    with pytest.raises(ValueError, match="reason"):
        submit_review(
            *args, decision=decision, reviewer="tester", ratings={}, comment=""
        )
    result = submit_review(
        *args,
        decision=decision,
        reviewer="tester",
        ratings={},
        comment="Wrong silhouette.",
    )
    assert result.state is state


def test_candidate_comparison_renders_previews_without_interpreting_prompt_as_html(
    tmp_path,
):
    store = AssetStore(tmp_path)
    a = pending(store, "asset_a")
    b = pending(store, "asset_b")
    candidates = store.list_current(state=AssetState.PENDING_REVIEW, category="props")
    page = candidate_page(store, a, candidates, b, "fixture-token")
    assert "/artifact/asset_a/1/renders/front.png" in page
    assert "/artifact/asset_b/1/renders/front.png" in page
    assert 'class="panels comparison"' in page
    assert 'name="token" type="hidden" value="fixture-token"' in page
    assert "<script>unsafe()" not in page
    assert "&lt;script&gt;unsafe()" in page
    assert "Candidate review" in page
    assert "asset_a" in queue_page(
        candidates, AssetState.PENDING_REVIEW, "props", ("props",), 1
    )


def test_blind_pair_page_exposes_previews_and_hides_assignment(tmp_path):
    from bbgen_reviewer.vision import pair_page, pairs

    folder = tmp_path / "pair-01"
    for label in ("original", "a", "b"):
        images = folder / label / "views"
        images.mkdir(parents=True)
        (images / "front.png").write_bytes(b"preview")
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "prompt": "Build a beetle.",
                "outcomes": {"a": "Rendered", "b": "Rendered"},
            }
        )
    )
    (folder / "assignment.json").write_text('{"a":"vision","b":"text"}')
    page = pair_page(tmp_path, folder.name, "fixture")
    assert pairs(tmp_path) == [folder]
    assert "Build a beetle." in page
    assert all(
        f"/pair-01/{label}/front.png" in page for label in ("original", "a", "b")
    )
    assert "assignment.json" not in page and '"vision"' not in page
    assert "Save blinded decision" in page
