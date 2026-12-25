"""Run the headless renderer for a batch of DSL inputs."""

import argparse
import json
from pathlib import Path

from .batch import render_batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--size", type=int, default=256, help="Square width and height in pixels"
    )
    parser.add_argument("--backend", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument("--perspective", action="store_true")
    parser.add_argument("--untextured", action="store_true")
    parser.add_argument("--silhouette", action="store_true")
    parser.add_argument("--depth", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.size <= 1024:
        parser.error("--size must be between 1 and 1024 pixels.")
    try:
        results = render_batch(
            args.sources,
            args.output,
            size=(args.size, args.size),
            backend=args.backend,
            perspective=args.perspective,
            untextured=args.untextured,
            silhouette=args.silhouette,
            depth=args.depth,
        )
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(results, indent=2))
    return int(any(asset["status"] == "error" for asset in results))


if __name__ == "__main__":
    raise SystemExit(main())
