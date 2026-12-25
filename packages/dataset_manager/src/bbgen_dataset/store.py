"""Atomic metadata updates backed by immutable content-addressed blobs."""

import hashlib
import os
import re
import sqlite3
import tempfile
from collections.abc import Mapping
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .records import (
    Artifact,
    AssetEvent,
    AssetRecord,
    AssetState,
    Provenance,
    RunVersions,
)

IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,95}")
PATH_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
DIGEST = re.compile(r"[0-9a-f]{64}")
MAX_ARTIFACT_BYTES = 32 * 1024 * 1024
MAX_RECORD_BYTES = 1024 * 1024
MAX_ARTIFACTS = 128
REQUIRED_FOR_REVIEW = {"prompt.txt", "model.dsl", "model.bbmodel", "validation.json"}
TRANSITIONS = {
    AssetState.DRAFT: {AssetState.DRAFT, AssetState.PENDING_REVIEW},
    AssetState.PENDING_REVIEW: {
        AssetState.PENDING_REVIEW,
        AssetState.ACCEPTED,
        AssetState.REJECTED,
        AssetState.REPAIR_REQUESTED,
    },
    AssetState.REPAIR_REQUESTED: {AssetState.REPAIR_REQUESTED, AssetState.DRAFT},
    AssetState.ACCEPTED: set(),
    AssetState.REJECTED: set(),
}


class AssetConflictError(RuntimeError):
    """An update used a stale revision or attempted to change a finalized version."""


class AssetIntegrityError(RuntimeError):
    """An artifact is missing or differs from the stored integrity record."""


def _event(action: str, details: dict) -> AssetEvent:
    return AssetEvent(
        action, datetime.now(UTC).isoformat(timespec="milliseconds"), details
    )


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _check_path(name):
    if (
        not isinstance(name, str)
        or len(name) > 256
        or not all(PATH_COMPONENT.fullmatch(part) for part in name.split("/"))
    ):
        raise ValueError(f"Invalid artifact name {name!r}.")


def _check_review(record):
    if record.state in (AssetState.DRAFT, AssetState.REPAIR_REQUESTED):
        return
    present = record.artifacts.keys()
    required = REQUIRED_FOR_REVIEW
    if record.state is not AssetState.PENDING_REVIEW:
        required = required | {"review.json"}
    missing = sorted(required - present)
    if not any(
        name.startswith("renders/") and name.endswith(".png") for name in present
    ):
        missing.append("renders/*.png")
    if not any(
        name.startswith("textures/") and name.endswith(".png") for name in present
    ):
        missing.append("textures/*.png")
    if missing:
        raise ValueError("Missing review artifacts: " + ", ".join(missing))


class AssetStore:
    """Store logical asset versions and atomically publish their artifact references."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.blobs = self.root / "blobs"
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "assets.sqlite3"
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS asset_records (
                    asset_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    record TEXT NOT NULL,
                    PRIMARY KEY (asset_id, version)
                )
                """
            )

    @contextmanager
    def _connection(self):
        with (
            closing(sqlite3.connect(self.database, timeout=10)) as connection,
            connection,
        ):
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection

    def _blob_path(self, digest):
        if not DIGEST.fullmatch(digest):
            raise AssetIntegrityError("Invalid blob digest.")
        return self.blobs / digest[:2] / digest

    def _store_blob(self, data):
        if type(data) is not bytes or len(data) > MAX_ARTIFACT_BYTES:
            raise ValueError("Artifact must be bytes no larger than 32 MiB.")
        digest = hashlib.sha256(data).hexdigest()
        path = self._blob_path(digest)
        path.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as staged:
            staged.write(data)
            staged.flush()
            os.fsync(staged.fileno())
            try:
                os.link(staged.name, path)
            except FileExistsError:
                with path.open("rb") as existing:
                    if existing.read(len(data) + 1) != data:
                        raise AssetIntegrityError(
                            "Content-addressed blob differs from existing data."
                        )
            _sync_directory(path.parent)
        _sync_directory(self.blobs)
        return Artifact(digest, len(data))

    def _artifacts(self, incoming, existing=None):
        artifacts = {} if existing is None else dict(existing)
        if len(artifacts.keys() | incoming.keys()) > MAX_ARTIFACTS:
            raise ValueError("Too many artifacts in one asset version.")
        for name, data in incoming.items():
            _check_path(name)
            artifacts[name] = self._store_blob(data)
        return artifacts

    @staticmethod
    def _encoded(record):
        _check_review(record)
        payload = record.serialize()
        if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
            raise ValueError("Asset metadata exceeds 1 MiB.")
        return payload

    @staticmethod
    def _get(connection, asset_id, version=None):
        if version is None:
            row = connection.execute(
                "SELECT record FROM asset_records WHERE asset_id = ? ORDER BY version DESC LIMIT 1",
                (asset_id,),
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT record FROM asset_records WHERE asset_id = ? AND version = ?",
                (asset_id, version),
            ).fetchone()
        if row is None:
            raise KeyError((asset_id, version))
        return AssetRecord.deserialize(row[0])

    def get(self, asset_id: str, version: int | None = None) -> AssetRecord:
        with self._connection() as connection:
            return self._get(connection, asset_id, version)

    def list_current(
        self,
        *,
        state: AssetState | None = None,
        category: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AssetRecord]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("Invalid asset listing limit or offset.")
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT a.record FROM asset_records AS a
                WHERE NOT EXISTS (
                    SELECT 1 FROM asset_records AS newer
                    WHERE newer.asset_id = a.asset_id AND newer.version > a.version
                )
                  AND (? IS NULL OR json_extract(a.record, '$.state') = ?)
                  AND (? IS NULL OR json_extract(a.record, '$.category') = ?)
                ORDER BY a.asset_id LIMIT ? OFFSET ?
                """,
                (state, state, category, category, limit, offset),
            )
            return [AssetRecord.deserialize(row[0]) for row in rows]

    def create(
        self,
        *,
        category: str,
        family: str,
        provenance: Provenance,
        versions: RunVersions,
        artifacts: Mapping[str, bytes],
        asset_id: str | None = None,
    ) -> AssetRecord:
        asset_id = f"asset_{uuid4().hex}" if asset_id is None else asset_id
        if not all(
            IDENTIFIER.fullmatch(value) for value in (asset_id, category, family)
        ):
            raise ValueError(
                "Asset ID, category, and family must be lowercase identifiers."
            )
        if not provenance.source or not provenance.license:
            raise ValueError(
                "Every asset needs a provenance source and license status."
            )
        record = AssetRecord(
            asset_id,
            1,
            1,
            AssetState.DRAFT,
            category,
            family,
            provenance,
            versions,
            self._artifacts(artifacts),
            (_event("created", {}),),
        )
        try:
            with self._connection() as connection:
                connection.execute(
                    "INSERT INTO asset_records VALUES (?, ?, ?)",
                    (asset_id, 1, self._encoded(record)),
                )
        except sqlite3.IntegrityError as error:
            raise AssetConflictError(f"Asset ID already exists: {asset_id}.") from error
        return record

    def update(
        self,
        record: AssetRecord,
        *,
        state: AssetState | None = None,
        artifacts: Mapping[str, bytes] | None = None,
        event: str = "updated",
        details: dict | None = None,
    ) -> AssetRecord:
        """Update the named version only if its revision still matches the caller's."""
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = self._get(connection, record.asset_id)
            desired = current.state if state is None else AssetState(state)
            if (current.version, current.revision) != (
                record.version,
                record.revision,
            ) or desired not in TRANSITIONS[current.state]:
                raise AssetConflictError(
                    "Stale revision or disallowed asset state transition."
                )
            changes = artifacts or {}
            if desired in {
                AssetState.ACCEPTED,
                AssetState.REJECTED,
                AssetState.REPAIR_REQUESTED,
            }:
                if (
                    current.state is AssetState.PENDING_REVIEW
                    and "review.json" not in changes
                ):
                    raise ValueError(
                        "A review decision must include its review.json artifact."
                    )
            existing = dict(current.artifacts)
            if desired is AssetState.DRAFT:
                existing.pop("review.json", None)
            updated = replace(
                current,
                state=desired,
                revision=current.revision + 1,
                artifacts=self._artifacts(changes, existing),
                history=(*current.history, _event(event, details or {})),
            )
            connection.execute(
                "UPDATE asset_records SET record = ? WHERE asset_id = ? AND version = ?",
                (self._encoded(updated), record.asset_id, record.version),
            )
        return updated

    def fork(
        self, record: AssetRecord, *, versions: RunVersions | None = None
    ) -> AssetRecord:
        """Start a new draft from the current final or repair-requested version."""
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = self._get(connection, record.asset_id)
            if (current.version, current.revision) != (record.version, record.revision):
                raise AssetConflictError("A fork requires the latest asset revision.")
            if current.state not in {
                AssetState.ACCEPTED,
                AssetState.REJECTED,
                AssetState.REPAIR_REQUESTED,
            }:
                raise AssetConflictError("Finish the current draft before forking.")
            newer = replace(
                current,
                version=current.version + 1,
                revision=1,
                state=AssetState.DRAFT,
                parent_version=current.version,
                versions=current.versions if versions is None else versions,
                artifacts={
                    key: val
                    for key, val in current.artifacts.items()
                    if key != "review.json"
                },
                history=(_event("forked", {"parent_version": current.version}),),
            )
            connection.execute(
                "INSERT INTO asset_records VALUES (?, ?, ?)",
                (newer.asset_id, newer.version, self._encoded(newer)),
            )
        return newer

    def read_artifact(self, record: AssetRecord, name: str) -> bytes:
        artifact = record.artifacts[name]
        if not 0 <= artifact.size <= MAX_ARTIFACT_BYTES:
            raise AssetIntegrityError("Invalid blob size.")
        path = self._blob_path(artifact.sha256)
        try:
            with path.open("rb") as blob:
                data = blob.read(artifact.size + 1)
        except FileNotFoundError as error:
            raise AssetIntegrityError(f"Missing asset artifact {name!r}.") from error
        if (
            len(data) != artifact.size
            or hashlib.sha256(data).hexdigest() != artifact.sha256
        ):
            raise AssetIntegrityError(
                f"Invalid size or digest for asset artifact {name!r}."
            )
        return data
