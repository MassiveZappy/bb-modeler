"""Derive compact rig-edit supervision from a frozen, approved rig release."""

import argparse
import json
import tempfile
from pathlib import Path

from bbgen_compiler import Group, parse_scene
from prepare_training_data import digest
from stage_teacher_rigs import (
    EDIT_SYSTEM,
    ROOT,
    apply_rig_edits,
    check_rest_preserved,
    motion_brief,
)


def derive_scene(source, case):
    scene = parse_scene(source)
    nodes = {node.id: node for node in scene.nodes}
    joints = set(case["joints"])
    if not joints or any(
        not isinstance(nodes[name], Group)
        or any(nodes[name].rotation_deg)
        or any(nodes[name].translation)
        for name in joints
    ):
        return None
    static_lines, group_lines, edits = [], [], []
    for line in source.splitlines():
        fields = line.split()
        if not fields or fields[0] not in {"group", "cuboid", "plane"}:
            static_lines.append(line)
            continue
        name = fields[1]
        if name in joints:
            group_lines.append(line)
            continue
        parent = nodes[name].parent
        if parent in joints:
            edits.append(f"parent {name} {parent}")
            while parent in joints:
                parent = nodes[parent].parent
            fields = [field for field in fields if not field.startswith("parent=")]
            if parent is not None:
                fields.append(f"parent={parent}")
            line = " ".join(fields)
        static_lines.append(line)
    rest = "\n".join(static_lines) + "\n"
    target = "\n".join([*group_lines, *edits]) + "\n"
    check_rest_preserved(scene, parse_scene(rest))
    rebuilt = parse_scene(apply_rig_edits(case, target, source=rest))
    if rebuilt.to_canonical_json() != scene.to_canonical_json():
        raise ValueError(f"Rig edits changed the approved scene {case['asset_id']}.")
    return rest, target


def read_frozen(directory, name):
    data = (directory / name).read_bytes()
    checksums = {
        filename: checksum
        for checksum, filename in (
            row.split("  ", 1)
            for row in (directory / "SHA256SUMS").read_text().splitlines()
        )
    }
    if checksums.get(name) != digest(data):
        raise ValueError(f"Frozen checksum mismatch for {name}.")
    return data


def freeze(source, output, benchmarks):
    source_manifest = read_frozen(source, "manifest.json")
    source_rows = read_frozen(source, "train.jsonl").splitlines()
    held_out = [
        row
        for manifest in benchmarks
        for row in json.loads(manifest.read_text())["cases"]
    ]
    families = {row["family"] for row in held_out}
    prompts = {" ".join(row["prompt"].casefold().split()) for row in held_out}
    entries, rows, skipped = [], [], []
    for entry, line in zip(
        json.loads(source_manifest)["assets"], source_rows, strict=True
    ):
        messages = json.loads(line)["messages"]
        prompt = messages[1]["content"]
        answer = messages[2]["content"]
        if (
            entry["split"] != "train"
            or entry["family"] in families
            or " ".join(prompt.casefold().split()) in prompts
        ):
            raise ValueError(f"Training split conflict for {entry['asset_id']}.")
        if (
            digest(answer.encode())
            != entry["artifact_checksums"]["model.dsl"]["sha256"]
        ):
            raise ValueError(f"Approved source hash mismatch for {entry['asset_id']}.")
        authored = derive_scene(answer, entry)
        if authored is None:
            skipped.append(entry["asset_id"])
            continue
        rest, target = authored
        _, request = motion_brief({**entry, "prompt": prompt}, source=rest)
        rows.append(
            {
                "messages": [
                    {"role": "system", "content": EDIT_SYSTEM},
                    {"role": "user", "content": request},
                    {"role": "assistant", "content": target},
                ]
            }
        )
        entries.append(
            {
                "asset_id": entry["asset_id"],
                "family": entry["family"],
                "split": "train",
                "task_kind": entry["task_kind"],
                "row": len(rows),
                "artifact_checksums": {
                    "prompt.txt": {"sha256": digest(request.encode())},
                    "model.dsl": {"sha256": digest(target.encode())},
                },
                "approved_source_sha256": digest(answer.encode()),
            }
        )
    if not rows or output.exists():
        raise ValueError("Expected eligible scenes and a new release path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        dest = Path(directory) / "release"
        dest.mkdir()
        benchmark = {"cases": held_out}
        (dest / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n")
        files = {
            "manifest.json": {
                "schema_version": 1,
                "release": output.name,
                "system_prompt_sha256": digest(EDIT_SYSTEM.encode()),
                "assets": entries,
            },
            "audit.json": {
                "retained": len(entries),
                "benchmark_sha256": digest((dest / "benchmark.json").read_bytes()),
                "approved_manifest_sha256": digest(source_manifest),
                "omitted_nonidentity_rest_joints": skipped,
            },
        }
        for name, value in files.items():
            (dest / name).write_text(json.dumps(value, indent=2) + "\n")
        (dest / "train.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows)
        )
        checksums = "".join(
            f"{digest(path.read_bytes())}  {path.name}\n"
            for path in sorted(dest.iterdir())
        )
        (dest / "SHA256SUMS").write_text(checksums)
        dest.rename(output)
    print(json.dumps(files["audit.json"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--development-manifest", type=Path, action="append", required=True
    )
    args = parser.parse_args()
    rig = ROOT / "benchmarks/rigging"
    freeze(
        args.release,
        args.output,
        [
            rig / "v1/manifest.json",
            rig / "v2/manifest.json",
            rig / "development/additional.json",
            *args.development_manifest,
        ],
    )


if __name__ == "__main__":
    main()
