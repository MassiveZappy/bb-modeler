"""Verify a paired gate run and report first-pass compilation by task kind."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from bbgen_validator import validate_source


def audit(run, manifest, selection):
    manifest_bytes = manifest.read_bytes()
    expected_digest = sha256(manifest_bytes).hexdigest()
    cases = json.loads(manifest_bytes)["cases"]
    kinds = Counter(case["task_kind"] for case in cases)
    if kinds != {"articulated_object": 5, "creature_rig": 5}:
        raise ValueError("Expected five cases of each rigging task kind.")
    metadata = json.loads((run / "run.json").read_text())
    selected = json.loads(selection.read_text())
    if metadata["adapter_sha256"] != selected["adapter_sha256"]:
        raise ValueError(
            "The evaluated adapter differs from the preselected checkpoint."
        )
    identifiers = {case["id"] for case in cases}
    if set(path.stem for path in run.glob("*.json")) != identifiers | {"run"}:
        raise ValueError(
            "The comparison directory does not match the frozen case list."
        )
    counts = {variant: Counter() for variant in ("base", "adapter")}
    rows = []
    for case in cases:
        identifier = case["id"]
        entry = json.loads((run / f"{identifier}.json").read_text())
        if entry["case"] != case or entry["benchmark_sha256"] != expected_digest:
            raise ValueError(f"Case or manifest mismatch for {identifier}.")
        if set(entry["results"]) != set(counts):
            raise ValueError(f"Missing or unexpected model result for {identifier}.")
        variants = {}
        for variant, result in entry["results"].items():
            status = "incomplete"
            issues = []
            if result["completed"]:
                validation = validate_source(result["content"].strip())
                if validation.valid:
                    status = "compiled"
                    counts[variant][case["task_kind"]] += 1
                else:
                    status = "invalid"
                    issues = [error.code for error in validation.errors]
            variants[variant] = {
                "status": status,
                "errors": issues,
                "tokens": result["tokens"],
                "elapsed_seconds": result["elapsed_seconds"],
            }
        rows.append({"id": identifier, "task_kind": case["task_kind"], **variants})
    return {
        "benchmark_sha256": expected_digest,
        "adapter_sha256": metadata["adapter_sha256"],
        "case_counts": dict(kinds),
        "compile_counts": {
            variant: {kind: tally[kind] for kind in kinds}
            for variant, tally in counts.items()
        },
        "student_compilation_floor_met": all(
            counts["adapter"][kind] >= 4 for kind in kinds
        ),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("run", "manifest", "selection"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.run, args.manifest, args.selection), indent=2))


if __name__ == "__main__":
    main()
