"""Versioned metadata for generated and curated assets."""

import json
from dataclasses import asdict, dataclass
from enum import StrEnum

SCHEMA_VERSION = 1


class AssetState(StrEnum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    REPAIR_REQUESTED = "repair_requested"


@dataclass(frozen=True, slots=True)
class RunVersions:
    git_commit: str
    dsl_version: str
    ir_version: str
    prompt_revision: str
    render_config: str
    teacher_model: str | None = None
    student_model: str | None = None
    dataset_manifest: str | None = None
    training_config: str | None = None


@dataclass(frozen=True, slots=True)
class Provenance:
    source: str
    license: str


@dataclass(frozen=True, slots=True)
class Artifact:
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class AssetEvent:
    action: str
    timestamp_utc: str
    details: dict


@dataclass(frozen=True, slots=True)
class AssetRecord:
    asset_id: str
    version: int
    revision: int
    state: AssetState
    category: str
    family: str
    provenance: Provenance
    versions: RunVersions
    artifacts: dict[str, Artifact]
    history: tuple[AssetEvent, ...]
    parent_version: int | None = None

    def serialize(self) -> str:
        return json.dumps(
            {"schema_version": SCHEMA_VERSION, **asdict(self)},
            allow_nan=False,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def deserialize(cls, value: str) -> "AssetRecord":
        record = json.loads(value)
        if record.pop("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported asset record schema.")
        record["state"] = AssetState(record["state"])
        record["provenance"] = Provenance(**record["provenance"])
        record["versions"] = RunVersions(**record["versions"])
        record["artifacts"] = {
            name: Artifact(**item) for name, item in record["artifacts"].items()
        }
        record["history"] = tuple(AssetEvent(**event) for event in record["history"])
        return cls(**record)
