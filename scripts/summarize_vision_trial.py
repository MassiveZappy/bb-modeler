"""Unblind a completed human repair review and count paired preferences."""

import argparse
import json
from collections import Counter
from pathlib import Path

from bbgen_reviewer.vision import pairs


def summarize(root):
    folders = pairs(root)
    if not folders:
        raise ValueError("No published comparison pairs.")
    missing = [pair.name for pair in folders if not (pair / "vote.json").is_file()]
    if missing:
        raise ValueError(
            "Save the remaining blind decisions before unblinding: "
            + ", ".join(missing)
        )
    votes = Counter()
    results = []
    for folder in folders:
        assignment = json.loads((folder / "assignment.json").read_text())
        vote = json.loads((folder / "vote.json").read_text())
        comparison = json.loads((folder / "comparison.json").read_text())
        winner = assignment.get(vote["choice"], vote["choice"])
        votes[winner] += 1
        results.append(
            {
                "pair": folder.name,
                "category": comparison["category"],
                "preference": winner,
                "notes": vote["notes"],
                "outcomes": {
                    arm: comparison["outcomes"][label]
                    for label, arm in assignment.items()
                },
            }
        )
    return {"pairs": len(results), "preferences": dict(votes), "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(summarize(args.trial), indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
