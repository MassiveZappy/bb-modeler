"""Freeze the owner-reviewed rig proofs and reserve their evaluation families."""

import argparse
import json
import tempfile
from hashlib import sha256
from pathlib import Path

from build_rig_proofs import ROOT, build

REPO = ROOT.parents[1]
SYSTEM = REPO / "benchmarks/text_to_dsl/v0.1/system.txt"
STATIC_BENCHMARK = SYSTEM.with_name("manifest.json")
RIG_BENCHMARK = REPO / "benchmarks/rigging/v1/manifest.json"
RIG_GATE = REPO / "benchmarks/rigging/v2/manifest.json"


def checksum(data):
    return sha256(data).hexdigest()


def write_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def freeze(output, geometry, review_paths):
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    geometry_manifest = geometry.read_bytes()
    geometry_families = {
        row["family"] for row in json.loads(geometry_manifest)["assets"]
    }
    static_benchmark = STATIC_BENCHMARK.read_bytes()
    static_holdout = {row["family"] for row in json.loads(static_benchmark)["cases"]}
    rig_benchmark = RIG_BENCHMARK.read_bytes()
    rig_holdout = {row["family"] for row in json.loads(rig_benchmark)["cases"]}
    gate = RIG_GATE.read_bytes()
    gate_cases = json.loads(gate)["cases"]
    gate_families = {row["family"] for row in gate_cases}
    gate_prompts = {" ".join(row["prompt"].casefold().split()) for row in gate_cases}
    if gate_families & (geometry_families | static_holdout | rig_holdout):
        raise ValueError("Release-gate families overlap existing data.")
    if rig_holdout & (geometry_families | static_holdout):
        raise ValueError("Rig held-out family overlaps existing data.")
    system = SYSTEM.read_bytes()
    entries, rows, approval_records = [], [], []
    for review_path in review_paths:
        source_dir = review_path.parent
        fixtures = (source_dir / "manifest.json").read_bytes()
        approvals = review_path.read_bytes()
        review_record = json.loads(approvals)
        if checksum(fixtures) != review_record["fixture_manifest_sha256"]:
            raise ValueError(
                "Joint or pose specification differs from the reviewed fixtures."
            )
        for fixture, review in zip(
            json.loads(fixtures)["scenes"], review_record["reviews"], strict=True
        ):
            name = fixture["name"]
            source = (source_dir / f"{name}.scene").read_bytes()
            if (
                review["asset_id"] != name
                or review["decision"] != "accept"
                or checksum(source) != review["source_sha256"]
                or fixture["family"] in static_holdout | rig_holdout | gate_families
                or " ".join(review["prompt"].casefold().split()) in gate_prompts
            ):
                raise ValueError(
                    f"Unapproved fixture or conflicting family for {name}."
                )
            prompt = review["prompt"]
            rows.append(
                {
                    "messages": [
                        {"role": "system", "content": system.decode("utf-8")},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": source.decode("utf-8")},
                    ]
                }
            )
            entries.append(
                {
                    **fixture,
                    "asset_id": name,
                    "category": review["category"],
                    "row": len(entries) + 1,
                    "split": "train",
                    "version": 1,
                    "artifact_checksums": {
                        "prompt.txt": {"sha256": checksum(prompt.encode("utf-8"))},
                        "model.dsl": {"sha256": checksum(source)},
                    },
                }
            )

        approval_records.append(review_record)
    if len({entry["asset_id"] for entry in entries}) != len(entries):
        raise ValueError("Duplicate rig asset IDs.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory) / "release"
        staging.mkdir()
        for review_path in review_paths:
            build(staging / "previews", review_path.parent)
        write_json(
            staging / "manifest.json",
            {
                "schema_version": 1,
                "release": output.name,
                "training_file": "train.jsonl",
                "system_prompt_sha256": checksum(system),
                "assets": entries,
            },
        )
        write_json(
            staging / "audit.json",
            {
                "retained": len(entries),
                "benchmark_sha256": checksum(rig_benchmark),
                "static_benchmark_sha256": checksum(static_benchmark),
                "geometry_manifest_sha256": checksum(geometry_manifest),
                "held_out_families": sorted(rig_holdout | gate_families),
                "rig_gate_sha256": checksum(gate),
                "task_counts": {
                    kind: sum(row["task_kind"] == kind for row in entries)
                    for kind in sorted({row["task_kind"] for row in entries})
                },
            },
        )
        if len(approval_records) == 1:
            (staging / "reviews.json").write_bytes(review_paths[0].read_bytes())
        else:
            write_json(staging / "reviews.json", approval_records)
        (staging / "benchmark.json").write_bytes(rig_benchmark)
        (staging / "release-gate.json").write_bytes(gate)
        (staging / "train.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8",
        )
        checksums = [
            f"{checksum(path.read_bytes())}  {path.relative_to(staging).as_posix()}\n"
            for path in sorted(staging.rglob("*"))
            if path.is_file()
        ]
        (staging / "SHA256SUMS").write_text("".join(checksums), encoding="utf-8")
        staging.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--geometry-manifest", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, action="append")
    args = parser.parse_args()
    freeze(
        args.output, args.geometry_manifest, args.reviews or [ROOT / "reviews-v1.json"]
    )


if __name__ == "__main__":
    main()
