"""Validate paired generations and stage editable anonymous review projects."""

import argparse
import json
import secrets
from pathlib import Path

from bbgen_blockbench_bridge import export_bbmodel
from bbgen_compiler import parse_scene
from bbgen_renderer import render
from bbgen_validator import validate_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    run = json.loads((args.input / "run.json").read_text())
    limit = run["max_new_tokens"]
    key = {}
    report = []
    for path in sorted(args.input.glob("*.json")):
        if path.name == "run.json":
            continue
        data = json.loads(path.read_text())
        case = data["case"]
        variants = list(data["results"])
        secrets.SystemRandom().shuffle(variants)
        case_report = {"case": case, "variants": {}}
        key[case["id"]] = dict(zip(("A", "B"), variants, strict=True))
        for label, variant in key[case["id"]].items():
            result = data["results"][variant]
            stem = f"{case['id']}-{label}"
            source = result["content"].strip()
            status = "incomplete"
            diagnostics = []
            if result["completed"] or result["tokens"] < limit:
                validation = validate_source(source)
                status = "valid" if validation.valid else "invalid"
                diagnostics = validation.to_dict()["errors"]
            if status == "valid":
                scene = parse_scene(source)
                (args.output / f"{stem}.bbmodel").write_text(
                    export_bbmodel(scene, name=stem)
                )
                render(scene, size=(480, 360)).image.save(args.output / f"{stem}.png")
            (args.output / f"{stem}.txt").write_text(source + "\n")
            case_report["variants"][label] = {
                "status": status,
                "diagnostics": diagnostics,
                "tokens": result["tokens"],
            }
        report.append(case_report)
    (args.output / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    guide = [
        "# Held-out model comparison",
        "",
        "For each prompt, choose A, B, or tie. Check requested parts and overall shape.",
        "For the rigs, open the projects in Blockbench and check the joint behavior.",
    ]
    for item in report:
        case = item["case"]
        guide.extend(("", f"## {case['id']}", "", case["prompt"], ""))
        for check in case.get("checks", case.get("required_features", [])):
            guide.append(f"- {check}")
        guide.append("")
        for label, result in item["variants"].items():
            stem = f"{case['id']}-{label}"
            if result["status"] == "valid":
                guide.append(
                    f"- [{label} project]({stem}.bbmodel) · [Preview]({stem}.png)"
                )
            else:
                guide.append(f"- {label} {result['status']} · [Raw output]({stem}.txt)")
    (args.output / "README.md").write_text("\n".join(guide) + "\n")
    key_path = args.output.with_name(args.output.name + "-key.json")
    with key_path.open("x", encoding="utf-8") as stream:
        json.dump(key, stream, indent=2)


if __name__ == "__main__":
    main()
