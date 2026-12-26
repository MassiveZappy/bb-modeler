"""Inspect the DSL symbol table and trial conservative repairs in development."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from bbgen_validator import validate_source

NODE_KINDS = {"group", "cuboid", "plane"}


def symbols(source):
    nodes = defaultdict(list)
    declarations = []
    for number, line in enumerate(source.splitlines(), 1):
        fields = line.split()
        if len(fields) < 2 or fields[0] not in NODE_KINDS:
            continue
        kind, identifier, *attributes = fields
        parent = next(
            (item[7:] for item in attributes if item.startswith("parent=")), None
        )
        declaration = {"line": number, "kind": kind, "id": identifier, "parent": parent}
        nodes[identifier].append(declaration)
        declarations.append(declaration)
    duplicates = {
        identifier: items for identifier, items in nodes.items() if len(items) > 1
    }
    invalid_parents = [
        declaration
        for declaration in declarations
        if declaration["parent"] is not None
        and not any(
            item["kind"] == "group" for item in nodes.get(declaration["parent"], [])
        )
    ]
    return duplicates, invalid_parents


def conservative_repair(source):
    """Remove exact repeats and disambiguate a single group/primitive collision.

    Parent references always resolve to groups. Ambiguous inter-group links and
    conflicting definitions remain for explicit review. Return a repair only
    if the real scene validator accepts the complete result.
    """
    original_duplicates, _ = symbols(source)
    if not original_duplicates:
        return None
    lines = source.splitlines()
    used_ids = {
        parts[1]
        for line in lines
        if len(parts := line.split()) >= 2 and parts[0] in NODE_KINDS
    }
    dropped = set()
    renamed = {}
    changes = []
    for identifier, records in original_duplicates.items():
        unique = {}
        for record in records:
            line = record["line"]
            key = tuple(lines[line - 1].split())
            if key in unique:
                dropped.add(line)
                changes.append(
                    {"line": line, "change": "drop_exact_repeat", "id": identifier}
                )
            else:
                unique[key] = record
        remaining = list(unique.values())
        if len(remaining) == 1:
            continue
        if (
            len(remaining) != 2
            or sum(item["kind"] == "group" for item in remaining) != 1
        ):
            return None
        item = next(record for record in remaining if record["kind"] != "group")
        suffix = "_shape"
        candidate = identifier[: 64 - len(suffix)] + suffix
        counter = 2
        while candidate in used_ids:
            suffix = f"_shape_{counter}"
            candidate = identifier[: 64 - len(suffix)] + suffix
            counter += 1
        used_ids.add(candidate)
        renamed[item["line"]] = candidate
        changes.append(
            {
                "line": item["line"],
                "change": "rename_primitive",
                "id": identifier,
                "new_id": candidate,
            }
        )
    result = []
    for number, line in enumerate(lines, 1):
        if number in dropped:
            continue
        if number in renamed:
            fields = line.split()
            fields[1] = renamed[number]
            line = " ".join(fields)
        result.append(line)
    repaired = "\n".join(result) + "\n"
    if not validate_source(repaired).valid:
        return None
    return {"source": repaired, "changes": changes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--trial-repair", action="store_true")
    args = parser.parse_args()
    report = []
    for path in sorted(args.run.glob("*.json")):
        if path.name == "run.json":
            continue
        entry = json.loads(path.read_text())
        for variant, result in entry["results"].items():
            source = result["content"].strip()
            validation = validate_source(source)
            duplicates, parents = symbols(source)
            row = {
                "case": entry["case"]["id"],
                "variant": variant,
                "complete": result["completed"],
                "compiled": result["completed"] and validation.valid,
                "first_error": validation.errors[0].code if validation.errors else None,
                "duplicates": duplicates,
                "non_group_or_missing_parents": parents,
            }
            if (
                args.trial_repair
                and result["completed"]
                and row["first_error"] == "duplicate_id"
            ):
                row["repair"] = conservative_repair(source)
            report.append(row)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
