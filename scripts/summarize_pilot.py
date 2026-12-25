"""Summarize recorded human decisions for a specific factory pilot batch."""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from bbgen_dataset import AssetState, AssetStore
from bbgen_reviewer import RUBRIC

REVIEWED = {AssetState.ACCEPTED, AssetState.REJECTED, AssetState.REPAIR_REQUESTED}


def summarize(store, assets):
    counts = Counter()
    categories = defaultdict(Counter)
    scores = defaultdict(list)
    feedback = []
    for asset_id in assets:
        record = store.get(asset_id, 1)
        counts[record.state] += 1
        categories[record.category][record.state] += 1
        if record.state not in REVIEWED:
            continue
        review = json.loads(store.read_artifact(record, "review.json"))
        for key, rating in review["ratings"].items():
            scores[key].append(rating)
        if review["comment"]:
            feedback.append(
                {
                    "asset": asset_id,
                    "category": record.category,
                    "decision": review["decision"],
                    "comment": review["comment"],
                }
            )

    def rates(counter):
        reviewed = sum(counter[state] for state in REVIEWED)
        return {
            "counts": dict(sorted(counter.items())),
            "reviewed": reviewed,
            "acceptance_rate": counter[AssetState.ACCEPTED] / reviewed
            if reviewed
            else None,
        }

    return {
        "batch_size": len(assets),
        **rates(counts),
        "by_category": {
            category: rates(counter) for category, counter in sorted(categories.items())
        },
        "rubric": {
            key: {
                "count": len(scores[key]),
                "mean": statistics.mean(scores[key]) if scores[key] else None,
            }
            for key in RUBRIC
        },
        "feedback": feedback,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--compiled-batch", required=True, type=Path)
    args = parser.parse_args()
    ids = [
        row["id"]
        for row in json.loads(args.compiled_batch.read_bytes())
        if row["state"] == "succeeded"
    ]
    if len(ids) != len(set(ids)):
        parser.error("The pilot batch contains duplicate candidate IDs.")
    print(json.dumps(summarize(AssetStore(args.assets), ids), indent=2))


if __name__ == "__main__":
    main()
