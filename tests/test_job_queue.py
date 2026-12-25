import subprocess
import sys
import time

import pytest
from bbgen_factory.queue import JobConflictError, JobQueue


def test_retry_backoff_and_idempotent_submission(tmp_path):
    now = [10.0]
    queue = JobQueue(tmp_path, retry_seconds=2, clock=lambda: now[0])
    job = queue.submit("stable-key", "render", {"scene": "asset_one"})
    assert queue.submit("stable-key", "render", {"scene": "asset_one"}) == job
    with pytest.raises(JobConflictError, match="another job"):
        queue.submit("stable-key", "render", {"scene": "asset_two"})
    lease = queue.claim("worker")
    assert queue.fail(lease, "transient worker error").state == "pending"
    now[0] = 11
    assert queue.claim("worker") is None
    now[0] = 12
    lease = queue.claim("worker")
    assert lease.job.attempts == 2
    finished = queue.succeed(lease, {"artifact_id": "asset_one"})
    assert finished.state == "succeeded"
    assert queue.get(job.id).result == {"artifact_id": "asset_one"}
    assert queue.claim("worker") is None


def test_heartbeat_and_stale_worker_fencing(tmp_path):
    now = [10.0]
    queue = JobQueue(tmp_path, lease_seconds=5, retry_seconds=0, clock=lambda: now[0])
    job = queue.submit("key", "render", {}, max_attempts=2)
    with queue.claim("worker-a") as old:
        now[0] = 14
        queue.heartbeat(old)
        now[0] = 18
        assert queue.claim("worker-b") is None
        now[0] = 20
        with queue.claim("worker-b") as current:
            assert current.job.id == job.id
            with pytest.raises(JobConflictError, match="no longer current"):
                queue.succeed(old, {})
            assert queue.fail(current, "retry budget exhausted").state == "failed"


def test_gpu_lock_survives_heartbeat_loss_and_recovers_after_process_death(tmp_path):
    marker = tmp_path / "worker-ready"
    now = [100.0]
    queue = JobQueue(tmp_path, lease_seconds=5, retry_seconds=0, clock=lambda: now[0])
    first = queue.submit("gpu-first", "render", {}, resource="gpu")
    program = """
import time
from pathlib import Path
import sys
from bbgen_factory.queue import JobQueue
queue = JobQueue(Path(sys.argv[1]), lease_seconds=5, retry_seconds=0, clock=lambda: 100.0)
with queue.claim("child", resource="gpu") as lease:
    Path(sys.argv[2]).write_text(lease.job.id)
    time.sleep(20)
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", program, str(tmp_path), str(marker)]
    )
    try:
        deadline = time.monotonic() + 5
        while (
            not marker.exists()
            and worker.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.02)
        assert marker.read_text() == first.id
        now[0] = 106
        restarted = JobQueue(tmp_path, retry_seconds=0, clock=lambda: now[0])
        assert restarted.claim("parent", resource="gpu") is None
    finally:
        if worker.poll() is None:
            worker.kill()
        worker.wait(timeout=5)

    restarted = JobQueue(tmp_path, retry_seconds=0, clock=lambda: now[0])
    with restarted.claim("parent", resource="gpu") as recovered:
        assert recovered.job.id == first.id
        assert recovered.job.attempts == 2
        assert len(recovered.pass_fds) == 1
        assert restarted.claim("another", resource="gpu") is None
        restarted.succeed(recovered, {"artifact_id": "one-result"})
    assert restarted.get(first.id).result == {"artifact_id": "one-result"}
    assert (
        restarted.submit("gpu-first", "render", {}, resource="gpu").state == "succeeded"
    )
