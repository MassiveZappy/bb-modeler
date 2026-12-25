"""Freeze a deduplicated, human-approved text-to-DSL training release."""

import argparse
import json
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .index import NEAR_DISTANCE, DatasetIndex, SplitConflictError
from .records import AssetState
from .store import AssetStore

RATINGS = {"fidelity", "silhouette", "palette", "craft", "editability", "style"}


def _approved(store):
    offset = 0
    while batch := store.list_current(state=AssetState.ACCEPTED, offset=offset):
        yield from batch
        offset += len(batch)


def _digest(data):
    return sha256(data).hexdigest()


def _normalized(text):
    return " ".join(text.casefold().split())


def _write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def freeze_release(store, destination, benchmark_path, system_path):
    """Publish one immutable release directory after staging every artifact."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Release path already exists: {destination}")
    benchmark_bytes = benchmark_path.read_bytes()
    benchmark = json.loads(benchmark_bytes)
    if benchmark["split"] != "benchmark_validation" or not benchmark["cases"]:
        raise ValueError("Expected the frozen benchmark validation manifest.")
    families = {case["family"] for case in benchmark["cases"]}
    prompts = {_normalized(case["prompt"]) for case in benchmark["cases"]}
    system_bytes = system_path.read_bytes()
    system = system_bytes.decode("utf-8")
    index = DatasetIndex(store)
    for family in sorted(families):
        index.reserve_family(family, "validation")

    eligible, excluded, matches = {}, [], {}
    approved = list(_approved(store))
    for record in approved:
        asset = record.asset_id
        prompt = store.read_artifact(record, "prompt.txt").decode("utf-8")
        review = json.loads(store.read_artifact(record, "review.json"))
        ratings = review.get("ratings", {})
        reviewed = (
            review.get("review_schema") == "0.1"
            and review.get("asset_id") == asset
            and review.get("version") == record.version
            and review.get("decision") == "accept"
            and review.get("reviewer")
            and ratings.keys() == RATINGS
            and all(
                type(score) is int and 0 <= score <= 4 for score in ratings.values()
            )
            and any(event.action == "human_review" for event in record.history)
        )
        if not reviewed:
            excluded.append({"asset_id": asset, "reason": "missing_human_review"})
            continue
        if record.family in families or _normalized(prompt) in prompts:
            excluded.append({"asset_id": asset, "reason": "benchmark_overlap"})
            continue
        try:
            index.register(asset, record.version, "train")
        except SplitConflictError as error:
            excluded.append(
                {"asset_id": asset, "reason": "split_conflict", "detail": str(error)}
            )
            continue
        eligible[asset] = (record, prompt, ratings)

    entries = {
        (entry["record"]["asset_id"], entry["record"]["version"]): entry["fingerprint"]
        for entry in index.export_manifest("train")["assets"]
    }
    retained = set()
    order = sorted(
        eligible, key=lambda asset: (-sum(eligible[asset][2].values()), asset)
    )
    for asset in order:
        record = eligible[asset][0]
        matches[asset] = index.duplicates(asset, record.version)
        duplicate = next(
            (
                match
                for match in matches[asset]
                if (match.asset_id, match.version) in retained
            ),
            None,
        )
        if duplicate:
            excluded.append(
                {
                    "asset_id": asset,
                    "version": record.version,
                    "reason": duplicate.kind,
                    "kept": duplicate.asset_id,
                    "kept_version": duplicate.version,
                    "distance": duplicate.distance,
                }
            )
        else:
            retained.add((asset, record.version))
    if not retained:
        raise ValueError("No eligible human-approved examples to freeze.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".release-", dir=destination.parent
    ) as temporary:
        root = Path(temporary) / "release"
        root.mkdir()
        previews = root / "previews"
        previews.mkdir()
        manifest = []
        with (root / "train.jsonl").open("w", encoding="utf-8") as stream:
            for row, (asset, version) in enumerate(sorted(retained), 1):
                record, prompt, ratings = eligible[asset]
                fingerprint = entries[asset, version]
                source = store.read_artifact(record, "model.dsl").decode("utf-8")
                preview = previews / f"{asset}.png"
                preview.write_bytes(store.read_artifact(record, fingerprint["preview"]))
                metadata = json.loads(record.serialize())
                manifest.append(
                    {
                        "asset_id": asset,
                        "version": version,
                        "split": "train",
                        "row": row,
                        "category": record.category,
                        "family": record.family,
                        "provenance": metadata["provenance"],
                        "versions": metadata["versions"],
                        "artifact_checksums": metadata["artifacts"],
                        "ratings": ratings,
                        "fingerprint": fingerprint,
                        "preview": preview.relative_to(root).as_posix(),
                    }
                )
                stream.write(
                    json.dumps(
                        {
                            "messages": [
                                {"role": "system", "content": system},
                                {"role": "user", "content": prompt},
                                {"role": "assistant", "content": source},
                            ]
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        audit = {
            "approved_versions": len(approved),
            "retained": len(manifest),
            "excluded": sorted(excluded, key=lambda item: item["asset_id"]),
            "category_counts": dict(Counter(row["category"] for row in manifest)),
            "family_counts": dict(Counter(row["family"] for row in manifest)),
            "benchmark_case_count": len(benchmark["cases"]),
            "benchmark_sha256": _digest(benchmark_bytes),
            "deduplication": {
                "near_preview_hamming_max": NEAR_DISTANCE,
                "priority": "highest total human rubric score, then stable asset ID",
            },
            "splits": {"train": len(manifest), "validation": 0, "test": 0},
        }
        _write_json(root / "audit.json", audit)
        _write_json(
            root / "manifest.json",
            {
                "schema_version": 1,
                "release": destination.name,
                "training_file": "train.jsonl",
                "system_prompt_sha256": _digest(system_bytes),
                "assets": manifest,
            },
        )
        files = sorted(path for path in root.rglob("*") if path.is_file())
        (root / "SHA256SUMS").write_text(
            "".join(
                f"{_digest(path.read_bytes())}  {path.relative_to(root).as_posix()}\n"
                for path in files
            ),
            encoding="utf-8",
        )
        root.rename(destination)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("assets", "output", "benchmark", "system-prompt"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    audit = freeze_release(
        AssetStore(args.assets), args.output, args.benchmark, args.system_prompt
    )
    print(json.dumps(audit, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
