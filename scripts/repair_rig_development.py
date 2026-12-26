"""Run one teacher-assisted graph repair on a selected development output."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from bbgen_factory.teacher import TeacherClient
from bbgen_validator import validate_source
from diagnose_rig_symbols import symbols

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "benchmarks/rigging/development"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--case", action="append", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    scope = {}
    for manifest in (
        DEV / "additional.json",
        ROOT / "benchmarks/rigging/v1/manifest.json",
    ):
        scope.update(
            {row["id"]: row for row in json.loads(manifest.read_text())["cases"]}
        )
    if set(args.case) - scope.keys():
        raise ValueError(
            "Teacher repair accepts only registered rigging development cases."
        )
    client = TeacherClient.from_env(socket_timeout=120)
    client.probe()
    system = (DEV / "hierarchy-system.txt").read_text()
    args.output.mkdir(parents=True, exist_ok=False)
    for identifier in args.case:
        raw = json.loads((args.run / f"{identifier}.json").read_text())
        case = scope[identifier]
        if raw["case"] != case:
            raise ValueError(f"The saved development case differs for {identifier}.")
        original = raw["results"]["adapter"]
        source = original["content"].strip()
        report = validate_source(source)
        duplicate, parents = symbols(source)
        diagnostics = {
            "complete": original["completed"],
            "validator_errors": report.to_dict()["errors"],
            "duplicate_nodes": duplicate,
            "unresolved_parents": parents,
        }
        request = (
            f"Asset request: {case['prompt']}\n"
            f"Required motion: {' '.join(case['checks'])}\n"
            "Correct the scene below. Return one complete DSL document. Preserve the "
            "identifiable geometry, but remove repeated or conflicting definitions, use "
            "one declaration for each joint, and attach each moving part to its intended "
            "joint. Keep fixed parts under the root. A nested joint must be parented to "
            "the upstream moving joint. Do not move fixed structure to make parsing pass.\n"
            f"Graph diagnostics: {json.dumps(diagnostics)}\n"
            f"Candidate DSL:\n{source}"
        )
        answer = client.generate(system, request, max_tokens=1400)
        result = asdict(answer)
        validation = validate_source(answer.content.strip())
        result.update(
            compiled=answer.finish_reason == "stop" and validation.valid,
            errors=validation.to_dict()["errors"],
        )
        artifact = {
            "case": case,
            "input": original,
            "diagnostics": diagnostics,
            "request": request,
            "repair": result,
        }
        (args.output / f"{identifier}.json").write_text(
            json.dumps(artifact, indent=2) + "\n"
        )
        print(identifier, "compiled" if result["compiled"] else "failed", flush=True)


if __name__ == "__main__":
    main()
