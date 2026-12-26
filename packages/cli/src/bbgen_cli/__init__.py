"""Unified compile, export, import, render, and validation commands."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from bbgen_blockbench_bridge import export_bbmodel, import_bbmodel
from bbgen_blockbench_bridge.importer import MAX_PROJECT_CHARS
from bbgen_compiler import SceneError, parse_scene
from bbgen_compiler.geometry import compile_transforms
from bbgen_compiler.materials import compile_atlas
from bbgen_compiler.parser import SOURCE_LIMIT
from bbgen_compiler.rig_edits import apply_rig_records
from bbgen_renderer.batch import render_batch, render_views
from bbgen_validator import validate_scene, validate_source


def _json(data):
    return json.dumps(data, indent=2, allow_nan=False) + "\n"


def _read(path, limit):
    with path.open(encoding="utf-8") as stream:
        return stream.read(limit + 1)


def _write(destination, content):
    if destination is None:
        sys.stdout.write(content)
        return
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=destination.parent
    ) as staged:
        staged.write(content)
        staged.flush()
        os.link(staged.name, destination)


def _validation(scene):
    return validate_scene(scene, atlas=compile_atlas(scene)).to_dict()


def _require_valid(scene):
    report = _validation(scene)
    if not report["valid"]:
        raise ValueError("; ".join(issue["message"] for issue in report["errors"]))
    return report


def _inspect(scene):
    return {
        "version": scene.version,
        "materials": len(scene.materials),
        "nodes": [
            {
                "id": item.node.id,
                "kind": item.node.kind,
                "parent": item.node.parent,
                "world_pivot": item.world_pivot,
                "bounds": item.bounds(),
            }
            for item in compile_transforms(scene)
        ],
        "validation": _validation(scene),
    }


def _build(scene, source, output, options):
    report = _require_valid(scene)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() or output.is_symlink():
        raise ValueError("The build output directory already exists.")
    with tempfile.TemporaryDirectory(prefix=".bbgen-", dir=output.parent) as temporary:
        stage = Path(temporary) / "build"
        stage.mkdir()
        (stage / "scene.ir.json").write_text(
            scene.to_canonical_json(), encoding="utf-8"
        )
        (stage / "model.bbmodel").write_text(
            export_bbmodel(scene, name=source.stem), encoding="utf-8"
        )
        (stage / "validation.json").write_text(_json(report), encoding="utf-8")
        render_views(scene, stage / "views", source_name=source.name, **options)
        stage.rename(output)
    return {
        "project": str(output / "model.bbmodel"),
        "ir": str(output / "scene.ir.json"),
        "validation": str(output / "validation.json"),
        "views": str(output / "views"),
    }


def _render_options(parser):
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--backend", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument("--perspective", action="store_true")
    parser.add_argument("--untextured", action="store_true")
    parser.add_argument("--silhouette", action="store_true")
    parser.add_argument("--depth", action="store_true")


def _get_render_options(args):
    if not 1 <= args.size <= 1024:
        raise ValueError("--size must be between 1 and 1024 pixels.")
    return {
        "size": (args.size, args.size),
        **{
            name: getattr(args, name)
            for name in ("backend", "perspective", "untextured", "silhouette", "depth")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, help_text in {
        "compile": "Convert DSL to canonical IR",
        "export": "Export an editable Generic Model .bbmodel",
        "import": "Import a supported .bbmodel as v0.1 DSL",
        "validate": "Report scene errors and warnings",
        "inspect": "Show hierarchy, world pivots, and bounds",
    }.items():
        subparser = commands.add_parser(command, help=help_text)
        subparser.add_argument("source", type=Path)
        subparser.add_argument("-o", "--output", type=Path)
    rig = commands.add_parser("rig-edits", help="Apply geometry-preserving rig records")
    rig.add_argument("source", type=Path)
    rig.add_argument("edits", type=Path)
    rig.add_argument("-o", "--output", type=Path)
    batch = commands.add_parser(
        "render", help="Render standard views for a batch of DSL files"
    )
    batch.add_argument("sources", nargs="+", type=Path)
    _render_options(batch)
    build = commands.add_parser("build", help="Validate, export and render a scene")
    build.add_argument("source", type=Path)
    _render_options(build)
    args = parser.parse_args()

    try:
        if args.command == "render":
            results = render_batch(
                args.sources, args.output, **_get_render_options(args)
            )
            _write(None, _json(results))
            return int(any(result["status"] == "error" for result in results))
        if args.command == "import":
            _write(args.output, import_bbmodel(_read(args.source, MAX_PROJECT_CHARS)))
            return 0

        text = _read(args.source, SOURCE_LIMIT)
        if args.command == "rig-edits":
            result = apply_rig_records(text, _read(args.edits, SOURCE_LIMIT))
            _require_valid(parse_scene(result))
            _write(args.output, result)
            return 0
        if args.command == "validate":
            report = validate_source(text).to_dict()
            _write(args.output, _json(report))
            return int(not report["valid"])

        scene = parse_scene(text)
        if args.command == "build":
            _write(
                None,
                _json(
                    _build(scene, args.source, args.output, _get_render_options(args))
                ),
            )
        elif args.command == "inspect":
            _write(args.output, _json(_inspect(scene)))
        elif args.command == "export":
            _require_valid(scene)
            _write(args.output, export_bbmodel(scene, name=args.source.stem))
        else:
            _write(args.output, scene.to_canonical_json())
    except SceneError as error:
        sys.stderr.write(_json({"diagnostic": error.as_dict()}))
        return 1
    except (ValueError, OSError, RuntimeError) as error:
        sys.stderr.write(_json({"message": str(error)}))
        return 1
    return 0
