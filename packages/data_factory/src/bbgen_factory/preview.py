"""Render compiled candidates and publish complete pending-review records."""

import argparse
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from bbgen_compiler import parse_scene
from bbgen_dataset import AssetState, AssetStore
from bbgen_renderer.batch import VIEWS, render_views
from PIL import Image

from .queue import Job, JobLease, JobQueue

RENDER_JOB = "render_candidate"


def enqueue_render(
    queue: JobQueue,
    store: AssetStore,
    asset_id: str,
    *,
    backend: str = "cpu",
    size: int = 192,
) -> Job:
    if backend not in {"cpu", "gpu"} or type(size) is not int or not 1 <= size <= 512:
        raise ValueError(
            "Factory previews require cpu or gpu, and a size from 1 to 512."
        )
    asset = store.get(asset_id)
    build = json.loads(store.read_artifact(asset, "compile-result.json"))
    if build["status"] != "compiled":
        raise ValueError(f"Candidate {asset_id} has no successful compilation.")
    return queue.submit(
        f"render:{asset_id}:{asset.version}",
        RENDER_JOB,
        {
            "asset_id": asset_id,
            "version": asset.version,
            "size": size,
            "backend": backend,
        },
        resource=backend,
        max_attempts=2,
    )


def _review_artifacts(scene, asset_id, size, backend):
    with tempfile.TemporaryDirectory(prefix="bbgen-preview-") as temporary:
        folder = Path(temporary) / "views"
        render_views(
            scene,
            folder,
            source_name=f"{asset_id}.scene",
            size=(size, size),
            backend=backend,
        )
        artifacts = {
            f"renders/{path.name}": path.read_bytes()
            for path in sorted(folder.iterdir())
        }
        coverage = {}
        for name in VIEWS:
            with Image.open(folder / f"{name}.png") as png:
                histogram = png.getchannel("A").histogram()
                coverage[name] = round(1 - histogram[0] / (size * size), 5)
        if not any(coverage.values()):
            raise ValueError("All standard render views are empty.")
        artifacts["render-analysis.json"] = (
            json.dumps(
                {
                    "backend": backend,
                    "foreground_fraction": coverage,
                    "teacher_vision": "unverified",
                },
                indent=2,
            )
            + "\n"
        ).encode()
        return artifacts


def process_preview(queue: JobQueue, lease: JobLease, store: AssetStore) -> Job:
    if lease.job.kind != RENDER_JOB:
        raise ValueError("The lease does not name a render job.")
    payload = lease.job.payload
    asset = store.get(payload["asset_id"], payload["version"])
    result = {
        "asset_id": asset.asset_id,
        "version": asset.version,
        "status": "pending_review",
    }
    if asset.state is AssetState.PENDING_REVIEW:
        return queue.succeed(lease, result)
    if asset.state is not AssetState.DRAFT:
        return queue.fail(
            lease, "The asset is no longer a renderable draft.", retryable=False
        )
    queue.heartbeat(lease)
    try:
        scene = parse_scene(store.read_artifact(asset, "model.dsl").decode())
        artifacts = _review_artifacts(
            scene, asset.asset_id, payload["size"], payload["backend"]
        )
    except ValueError as error:
        return queue.fail(lease, str(error), retryable=False)
    except (OSError, RuntimeError) as error:
        return queue.fail(lease, type(error).__name__, retryable=True)
    queue.heartbeat(lease)
    store.update(
        asset,
        state=AssetState.PENDING_REVIEW,
        artifacts=artifacts,
        event="rendered_and_submitted",
        details={"backend": payload["backend"]},
    )
    return queue.succeed(lease, result)


def _batch_ids(path):
    data = json.loads(path.read_bytes())
    return [row["id"] for row in data if row["state"] == "succeeded"]


def main(argv: Sequence[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--compiled-batch", type=Path, required=True)
    parser.add_argument("--backend", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument("--size", type=int, default=192)
    args = parser.parse_args(argv)
    queue = JobQueue(args.state / "queue", lease_seconds=150, retry_seconds=0)
    store = AssetStore(args.state / "assets")
    ids = _batch_ids(args.compiled_batch)
    jobs = [
        enqueue_render(queue, store, name, backend=args.backend, size=args.size)
        for name in ids
    ]
    while any(queue.get(job.id).state == "pending" for job in jobs):
        lease = queue.claim("preview-cli", resource=args.backend, kind=RENDER_JOB)
        if lease is None:
            break
        with lease:
            result = process_preview(queue, lease, store)
        print(f"{result.key} {result.state}", file=sys.stderr, flush=True)
    outcomes = [queue.get(job.id) for job in jobs]
    print(
        json.dumps(
            [
                {
                    "id": row.payload["asset_id"],
                    "state": row.state,
                    "result": row.result,
                    "last_error": row.last_error,
                }
                for row in outcomes
            ],
            indent=2,
        )
    )
    return int(any(row.state != "succeeded" for row in outcomes))


if __name__ == "__main__":
    raise SystemExit(main())
