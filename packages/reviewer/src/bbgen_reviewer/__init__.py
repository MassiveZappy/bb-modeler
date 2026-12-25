"""Human review of generated asset candidates."""

import json
from datetime import UTC, datetime

from bbgen_dataset import AssetConflictError, AssetState, AssetStore

RUBRIC = {
    "fidelity": "Prompt fidelity",
    "silhouette": "Silhouette and proportions",
    "palette": "Palette",
    "craft": "Geometric craft",
    "editability": "Editability",
    "style": "Style",
}
DECISIONS = {
    "accept": AssetState.ACCEPTED,
    "reject": AssetState.REJECTED,
    "repair": AssetState.REPAIR_REQUESTED,
}


def submit_review(
    store: AssetStore,
    asset_id: str,
    version: int,
    revision: int,
    *,
    decision: str,
    reviewer: str,
    ratings: dict[str, int],
    comment: str,
):
    if decision not in DECISIONS:
        raise ValueError("Select accept, reject, or request repair.")
    reviewer = reviewer.strip()
    comment = comment.strip()
    if not 1 <= len(reviewer) <= 80 or len(comment) > 4000:
        raise ValueError(
            "Enter a reviewer name and keep comments within 4,000 characters."
        )
    if ratings.keys() - RUBRIC.keys() or any(
        type(value) is not int or not 0 <= value <= 4 for value in ratings.values()
    ):
        raise ValueError("Rubric ratings must be integers from zero to four.")
    if decision == "accept" and ratings.keys() != RUBRIC.keys():
        raise ValueError("Rate all six criteria before accepting this asset.")
    if decision != "accept" and not comment:
        raise ValueError("Add a reason before rejecting or requesting repair.")

    record = store.get(asset_id, version)
    if record.state is not AssetState.PENDING_REVIEW or record.revision != revision:
        raise AssetConflictError("The pending review changed. Reload the candidate.")
    review = {
        "review_schema": "0.1",
        "asset_id": asset_id,
        "version": version,
        "reviewer": reviewer,
        "decision": decision,
        "ratings": ratings,
        "comment": comment,
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="milliseconds"),
    }
    return store.update(
        record,
        state=DECISIONS[decision],
        artifacts={
            "review.json": (
                json.dumps(review, ensure_ascii=False, indent=2) + "\n"
            ).encode()
        },
        event="human_review",
        details={"decision": decision, "reviewer": reviewer},
    )
