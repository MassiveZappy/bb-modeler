"""SQLite job scheduling with fenced attempts and a process-owned GPU lock."""

import fcntl
import json
import math
import os
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

RESOURCES = {"cpu", "gpu"}
MAX_JSON_BYTES = 256 * 1024


class JobConflictError(RuntimeError):
    """A request conflicts with an existing job or a newer attempt."""


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    key: str
    kind: str
    resource: str
    state: str
    payload: dict
    result: dict | None
    attempts: int
    max_attempts: int
    last_error: str | None


class JobLease:
    """An active attempt. Use as a context manager to release its local resources."""

    def __init__(self, job: Job, token: str, queue_path: Path, gpu_fd: int | None):
        self.job = job
        self._token = token
        self._queue_path = queue_path
        self._gpu_fd = gpu_fd
        self._closed = False

    @property
    def pass_fds(self) -> tuple[int, ...]:
        """Preserve the GPU lock when spawning the process that performs GPU work."""
        return () if self._gpu_fd is None else (self._gpu_fd,)

    def close(self):
        if self._gpu_fd is not None:
            os.close(self._gpu_fd)
            self._gpu_fd = None
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Job payloads and results must be JSON objects.")
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode()) > MAX_JSON_BYTES:
        raise ValueError("Job JSON exceeds the queue size limit.")
    return encoded


def _as_job(row):
    return Job(
        row["id"],
        row["job_key"],
        row["kind"],
        row["resource"],
        row["state"],
        json.loads(row["payload"]),
        json.loads(row["result"]) if row["result"] else None,
        row["attempts"],
        row["max_attempts"],
        row["last_error"],
    )


class JobQueue:
    def __init__(
        self,
        root: Path,
        *,
        lease_seconds: float = 30,
        retry_seconds: float = 2,
        clock: Callable[[], float] = time.time,
    ):
        if not math.isfinite(lease_seconds) or not 0 < lease_seconds <= 3600:
            raise ValueError("Lease duration must be positive and at most one hour.")
        if not math.isfinite(retry_seconds) or not 0 <= retry_seconds <= 300:
            raise ValueError("Retry delay must be between zero and 300 seconds.")
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        self.database = root / "jobs.sqlite3"
        self.gpu_lock = root / "gpu.lock"
        self._clock = clock
        self.lease_seconds = lease_seconds
        self.retry_seconds = retry_seconds
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    job_key TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL,
                    resource TEXT NOT NULL CHECK (resource IN ('cpu', 'gpu')),
                    state TEXT NOT NULL CHECK (state IN ('pending','running','succeeded','failed')),
                    payload TEXT NOT NULL,
                    result TEXT,
                    attempts INTEGER NOT NULL,
                    max_attempts INTEGER NOT NULL,
                    available_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    worker TEXT,
                    token TEXT,
                    lease_until REAL,
                    last_error TEXT
                );
                CREATE INDEX IF NOT EXISTS next_job ON jobs (resource, state, available_at, created_at);
                CREATE INDEX IF NOT EXISTS expired_job ON jobs (state, lease_until);
                """
            )

    @contextmanager
    def _connection(self):
        with (
            closing(sqlite3.connect(self.database, timeout=10)) as connection,
            connection,
        ):
            connection.row_factory = sqlite3.Row
            yield connection

    def submit(
        self,
        key: str,
        kind: str,
        payload: dict,
        *,
        resource: str = "cpu",
        max_attempts: int = 3,
    ) -> Job:
        if (
            not key
            or len(key) > 160
            or not kind
            or len(kind) > 80
            or resource not in RESOURCES
            or type(max_attempts) is not int
            or not 1 <= max_attempts <= 10
        ):
            raise ValueError("Invalid job specification.")
        encoded = _object(payload)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = self._clock()
            connection.execute(
                """
                INSERT INTO jobs (id, job_key, kind, resource, state, payload, attempts,
                                  max_attempts, available_at, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?, 0, ?, ?, ?)
                ON CONFLICT(job_key) DO NOTHING
                """,
                (
                    "job_" + uuid4().hex,
                    key,
                    kind,
                    resource,
                    encoded,
                    max_attempts,
                    now,
                    now,
                ),
            )
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_key = ?", (key,)
            ).fetchone()
            if (row["kind"], row["payload"], row["resource"], row["max_attempts"]) != (
                kind,
                encoded,
                resource,
                max_attempts,
            ):
                raise JobConflictError(
                    "The idempotency key already names another job specification."
                )
            return _as_job(row)

    def get(self, job_id: str) -> Job:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            return _as_job(row)

    def _retry_at(self, now, attempts):
        return now + min(300, self.retry_seconds * 2 ** (attempts - 1))

    def _recover(self, connection, now):
        rows = connection.execute(
            "SELECT id, attempts, max_attempts FROM jobs WHERE state = 'running' AND lease_until <= ?",
            (now,),
        ).fetchall()
        for row in rows:
            state = "pending" if row["attempts"] < row["max_attempts"] else "failed"
            connection.execute(
                """
                UPDATE jobs SET state = ?, available_at = ?, token = NULL,
                                lease_until = NULL, worker = NULL, last_error = 'Worker lease expired'
                WHERE id = ?
                """,
                (state, self._retry_at(now, row["attempts"]), row["id"]),
            )

    def _claim(self, worker, resource, gpu_fd, kind):
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = self._clock()
            self._recover(connection, now)
            row = connection.execute(
                """
                SELECT id FROM jobs
                WHERE resource = ? AND state = 'pending' AND available_at <= ?
                  AND (? IS NULL OR kind = ?)
                ORDER BY available_at, created_at, id LIMIT 1
                """,
                (resource, now, kind, kind),
            ).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            claimed = connection.execute(
                """
                UPDATE jobs SET state = 'running', worker = ?, token = ?,
                                lease_until = ?, attempts = attempts + 1
                WHERE id = ? RETURNING *
                """,
                (worker, token, now + self.lease_seconds, row["id"]),
            ).fetchone()
            return JobLease(_as_job(claimed), token, self.database, gpu_fd)

    def claim(
        self, worker: str, *, resource: str = "cpu", kind: str | None = None
    ) -> JobLease | None:
        if not worker or len(worker) > 160 or resource not in RESOURCES:
            raise ValueError("Invalid worker identifier or resource.")
        gpu_fd = None
        lease = None
        try:
            if resource == "gpu":
                gpu_fd = os.open(self.gpu_lock, os.O_CREAT | os.O_RDWR, 0o600)
                try:
                    fcntl.flock(gpu_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return None
            lease = self._claim(worker, resource, gpu_fd, kind)
            return lease
        finally:
            if gpu_fd is not None and lease is None:
                os.close(gpu_fd)

    @contextmanager
    def _live_attempt(self, lease):
        if lease._closed or lease._queue_path != self.database:
            raise JobConflictError("The attempt is closed or belongs to another queue.")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = self._clock()
            row = connection.execute(
                """
                SELECT * FROM jobs
                WHERE id = ? AND state = 'running' AND token = ? AND lease_until > ?
                """,
                (lease.job.id, lease._token, now),
            ).fetchone()
            if row is None:
                raise JobConflictError("The worker attempt is no longer current.")
            yield connection, row, now

    def heartbeat(self, lease: JobLease) -> None:
        with self._live_attempt(lease) as (connection, row, now):
            connection.execute(
                "UPDATE jobs SET lease_until = ? WHERE id = ?",
                (now + self.lease_seconds, row["id"]),
            )

    def succeed(self, lease: JobLease, result: dict) -> Job:
        return self._finish(lease, result=_object(result))

    def fail(self, lease: JobLease, error: str, *, retryable: bool = True) -> Job:
        if not error or len(error) > 8192:
            raise ValueError("Provide a bounded failure description.")
        return self._finish(lease, error=error, retryable=retryable)

    def _finish(self, lease, *, result=None, error=None, retryable=False):
        with self._live_attempt(lease) as (connection, row, now):
            if error is None:
                state = "succeeded"
            elif retryable and row["attempts"] < row["max_attempts"]:
                state = "pending"
            else:
                state = "failed"
            available = (
                self._retry_at(now, row["attempts"]) if state == "pending" else now
            )
            updated = connection.execute(
                """
                UPDATE jobs SET state = ?, result = ?, last_error = ?, available_at = ?,
                                token = NULL, lease_until = NULL, worker = NULL
                WHERE id = ? RETURNING *
                """,
                (state, result, error, available, row["id"]),
            ).fetchone()
        lease.close()
        return _as_job(updated)
