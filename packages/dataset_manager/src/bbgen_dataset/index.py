"""Search accepted assets and enforce split isolation at index insertion."""

import hashlib
import json
from dataclasses import asdict, dataclass
from io import BytesIO

from bbgen_compiler import parse_scene
from PIL import Image

from .records import AssetRecord, AssetState
from .store import IDENTIFIER, AssetStore

SPLITS = {"train", "validation", "test"}
NEAR_DISTANCE = 5
BAND_WIDTHS = (11, 11, 11, 11, 10, 10)


class SplitConflictError(ValueError):
    """A family or known duplicate is already assigned to a different split."""


@dataclass(frozen=True, slots=True)
class DuplicateMatch:
    asset_id: str
    version: int
    split: str
    kind: str
    distance: int


@dataclass(frozen=True, slots=True)
class Fingerprint:
    canonical_scene: str
    preview_pixels: str
    difference_hash: str
    preview: str


def _bands(hash_value):
    value = int(hash_value, 16)
    for band, width in enumerate(BAND_WIDTHS):
        yield band, value & ((1 << width) - 1)
        value >>= width


def _fingerprint(store, record):
    source = store.read_artifact(record, "model.dsl").decode("utf-8")
    canonical = parse_scene(source).to_canonical_json()
    candidates = sorted(
        name
        for name in record.artifacts
        if name.startswith("renders/") and name.endswith(".png")
    )
    preferred = ("renders/three-quarter.png", "renders/front.png")
    name = next((name for name in preferred if name in candidates), candidates[0])
    data = store.read_artifact(record, name)
    with Image.open(BytesIO(data), formats=["PNG"]) as png:
        if png.width > 2048 or png.height > 2048:
            raise ValueError("Indexed previews must fit within 2048 × 2048 pixels.")
        with png.convert("RGBA") as image:
            exact_preview = hashlib.sha256(
                f"{image.width}x{image.height}:RGBA:".encode() + image.tobytes()
            ).hexdigest()
            # Use a fixed neutral composite so unseen transparent RGB does not bias dHash.
            background = Image.new("RGBA", image.size, (176, 176, 176, 255))
            background.alpha_composite(image)
            samples = list(
                background.convert("L")
                .resize((9, 8), Image.Resampling.BILINEAR)
                .get_flattened_data()
            )
    difference = 0
    for row in range(8):
        for column in range(8):
            i = row * 9 + column
            difference = (difference << 1) | (samples[i] > samples[i + 1])
    return Fingerprint(
        hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        exact_preview,
        f"{difference:016x}",
        name,
    )


def _check_split(split):
    if split not in SPLITS:
        raise ValueError(f"Unknown dataset split {split!r}.")


class DatasetIndex:
    def __init__(self, store: AssetStore):
        self.store = store
        with store._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS family_splits (
                    family TEXT PRIMARY KEY,
                    split TEXT NOT NULL CHECK (split IN ('train', 'validation', 'test'))
                );
                CREATE TABLE IF NOT EXISTS dataset_index (
                    asset_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    family TEXT NOT NULL REFERENCES family_splits (family),
                    canonical_scene TEXT NOT NULL,
                    preview_pixels TEXT NOT NULL,
                    difference_hash TEXT NOT NULL,
                    preview TEXT NOT NULL,
                    PRIMARY KEY (asset_id, version),
                    FOREIGN KEY (asset_id, version) REFERENCES asset_records (asset_id, version)
                );
                CREATE INDEX IF NOT EXISTS dataset_category ON dataset_index (category);
                CREATE INDEX IF NOT EXISTS dataset_family ON dataset_index (family);
                CREATE INDEX IF NOT EXISTS dataset_scene_hash ON dataset_index (canonical_scene);
                CREATE INDEX IF NOT EXISTS dataset_pixel_hash ON dataset_index (preview_pixels);
                CREATE TABLE IF NOT EXISTS preview_bands (
                    band INTEGER NOT NULL,
                    value INTEGER NOT NULL,
                    asset_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    PRIMARY KEY (band, value, asset_id, version),
                    FOREIGN KEY (asset_id, version) REFERENCES dataset_index (asset_id, version)
                );
                """
            )

    @staticmethod
    def _assign(connection, family, split):
        row = connection.execute(
            "SELECT split FROM family_splits WHERE family = ?", (family,)
        ).fetchone()
        if row is not None and row[0] != split:
            raise SplitConflictError(f"Family {family!r} is reserved for {row[0]}.")
        connection.execute(
            "INSERT OR IGNORE INTO family_splits VALUES (?, ?)", (family, split)
        )

    def reserve_family(self, family: str, split: str) -> None:
        """Assign a family before indexing it, including known holdout families."""
        _check_split(split)
        if not IDENTIFIER.fullmatch(family):
            raise ValueError("Invalid dataset family.")
        with self.store._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._assign(connection, family, split)

    @staticmethod
    def _matches(connection, record, fingerprint):
        bands = tuple(_bands(fingerprint.difference_hash))
        band_matches = " OR ".join("(band = ? AND value = ?)" for _ in bands)
        rows = connection.execute(
            f"""
            WITH candidates AS (
                SELECT asset_id, version FROM dataset_index WHERE canonical_scene = ?
                UNION SELECT asset_id, version FROM dataset_index WHERE preview_pixels = ?
                UNION SELECT asset_id, version FROM preview_bands WHERE {band_matches}
            )
            SELECT d.asset_id, d.version, f.split, d.canonical_scene, d.preview_pixels, d.difference_hash
            FROM candidates AS c
            JOIN dataset_index AS d USING (asset_id, version)
            JOIN family_splits AS f ON f.family = d.family
            ORDER BY d.asset_id, d.version
            """,
            (
                fingerprint.canonical_scene,
                fingerprint.preview_pixels,
                *(value for pair in bands for value in pair),
            ),
        )
        matches = []
        for name, version, split, scene_hash, pixel_hash, diff_hash in rows:
            if (name, version) == (record.asset_id, record.version):
                continue
            distance = (
                int(diff_hash, 16) ^ int(fingerprint.difference_hash, 16)
            ).bit_count()
            if scene_hash == fingerprint.canonical_scene:
                matches.append(
                    DuplicateMatch(name, version, split, "exact_scene", distance)
                )
            elif pixel_hash == fingerprint.preview_pixels:
                matches.append(
                    DuplicateMatch(name, version, split, "exact_preview", distance)
                )
            elif distance <= NEAR_DISTANCE:
                matches.append(
                    DuplicateMatch(name, version, split, "near_preview", distance)
                )
        return tuple(matches)

    def register(
        self, asset_id: str, version: int, split: str
    ) -> tuple[DuplicateMatch, ...]:
        _check_split(split)
        record = self.store.get(asset_id, version)
        if record.state is not AssetState.ACCEPTED:
            raise ValueError(
                "Only accepted asset versions can enter the dataset index."
            )
        fingerprint = _fingerprint(self.store, record)
        with self.store._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._assign(connection, record.family, split)
            matches = self._matches(connection, record, fingerprint)
            foreign = next((match for match in matches if match.split != split), None)
            if foreign is not None:
                raise SplitConflictError(
                    f"{foreign.kind} matches {foreign.asset_id} v{foreign.version} in {foreign.split}."
                )
            connection.execute(
                "INSERT OR IGNORE INTO dataset_index VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    asset_id,
                    version,
                    record.category,
                    record.family,
                    fingerprint.canonical_scene,
                    fingerprint.preview_pixels,
                    fingerprint.difference_hash,
                    fingerprint.preview,
                ),
            )
            connection.executemany(
                "INSERT OR IGNORE INTO preview_bands VALUES (?, ?, ?, ?)",
                (
                    (band, value, asset_id, version)
                    for band, value in _bands(fingerprint.difference_hash)
                ),
            )
        return matches

    def export_manifest(self, split: str, *, category: str | None = None) -> dict:
        """Return the latest accepted indexed version of each asset in stable ID order."""
        _check_split(split)
        with self.store._connection() as connection:
            rows = connection.execute(
                """
                SELECT a.record, d.canonical_scene, d.preview_pixels, d.difference_hash, d.preview
                FROM dataset_index AS d
                JOIN family_splits AS f ON f.family = d.family
                JOIN asset_records AS a USING (asset_id, version)
                WHERE f.split = ? AND (? IS NULL OR d.category = ?)
                  AND NOT EXISTS (
                    SELECT 1 FROM dataset_index AS newer
                    WHERE newer.asset_id = d.asset_id AND newer.version > d.version
                  )
                ORDER BY d.asset_id
                """,
                (split, category, category),
            )
            entries = [
                {
                    "record": json.loads(record),
                    "fingerprint": asdict(
                        Fingerprint(scene, pixels, difference, preview)
                    ),
                }
                for record, scene, pixels, difference, preview in rows
            ]
        return {"schema_version": 1, "split": split, "assets": entries}

    def duplicates(self, asset_id: str, version: int) -> tuple[DuplicateMatch, ...]:
        record: AssetRecord = self.store.get(asset_id, version)
        fingerprint = _fingerprint(self.store, record)
        with self.store._connection() as connection:
            return self._matches(connection, record, fingerprint)
