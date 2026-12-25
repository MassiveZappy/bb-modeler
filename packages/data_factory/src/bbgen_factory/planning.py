"""Deterministic teacher and procedural candidate plans."""

import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path

PROMPT_REVISION = "factory-v0.2"
MAX_BATCH = 100

REPAIR_RECIPES = {
    "creatures": (
        "Center the shell on the body and slightly overlap adjacent plates. The lowest shell "
        "plate should cover nearly all the back. Keep left and right legs in matched pairs, with "
        "each leg touching the body. Place two forward antennae attached to the head, with tips "
        "attached to the antennae and eyes attached to the head."
    ),
    "mechanical_vehicles": (
        "Build one continuous dark belt along the whole conveyor, with each cross slat directly "
        "touching its top surface. Mount a separate motor outside one side rail near the end "
        "roller. Show a short drive shaft joining the side motor to that roller. Use muted steel "
        "tones on rails and supports, with accent color confined to small details."
    ),
}

PALETTES = {
    "coastal": ("#345C73", "#59A89D", "#D8B275"),
    "orchard": ("#58474A", "#7D9760", "#DDAB70"),
    "dusk": ("#54466B", "#8870A6", "#E6C28B"),
}
TAXONOMY = {
    "props_tools": (
        "tide_marker",
        "a dockside tide marker with a stepped base and contrasting level bands",
    ),
    "furniture": (
        "market_display",
        "an open market stand with removable display trays on slender posts",
    ),
    "mechanical_vehicles": (
        "belt_transfer",
        "an industrial conveyor with cross slats and a motor at one end",
    ),
    "structures": (
        "sluice_weir",
        "a small canal sluice with two stone banks and a central raised gate",
    ),
    "creatures": (
        "amber_beetle",
        "a low beetle with tiered armor, paired legs, and bright antenna tips",
    ),
}


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    id: str
    mode: str
    category: str
    family: str
    prompt_revision: str
    complexity: int
    style: str
    prompt: str
    seed_example: str
    provenance: str
    source: str | None = None


def _cube(identifier, material, center, size):
    center = ",".join(format(value, ".8g") for value in center)
    size = ",".join(format(value, ".8g") for value in size)
    return f"cuboid {identifier} parent=assembly material={material} center={center} size={size}"


def _tide_marker(count, width):
    yield _cube("foot", "base", (0, 0.4, 0), (width, 0.8, width))
    yield _cube("mast", "base", (0, count * 0.65 + 0.8, 0), (0.85, count * 1.3, 0.85))
    for i in range(count):
        yield _cube(
            f"band_{i}",
            "accent" if i % 2 else "trim",
            (0, 1.45 + i * 1.3, 0),
            (1.12, 0.45, 1.1),
        )
    yield _cube("cap", "accent", (0, count * 1.3 + 1.0, 0), (1.45, 0.42, 1.45))


def _market_display(count, width):
    for side in (-1, 1):
        for edge in (-1, 1):
            suffix = f"{'r' if side > 0 else 'l'}{'f' if edge > 0 else 'b'}"
            yield _cube(
                f"post_{suffix}",
                "base",
                (side * (width / 2 - 0.25), count * 0.65, edge * 1.28),
                (0.5, count * 1.3, 0.5),
            )
    for i in range(count):
        height = 0.71 + i * 1.28
        yield _cube(f"deck_{i}", "trim", (0, height, 0), (width, 0.23, 3.0))
        yield _cube(
            f"rail_{i}", "accent", (0, height + 0.22, 1.37), (width, 0.21, 0.26)
        )


def _belt_transfer(count, width):
    span = count * 1.5
    yield _cube("belt", "base", (0, 1.6, 0), (width, 0.4, span + 1))
    yield _cube("motor", "accent", (width / 2, 1.15, -span / 2), (1.3, 1.4, 1.6))
    for side in (-1, 1):
        yield _cube(
            "rail_l" if side == -1 else "rail_r",
            "trim",
            (side * width / 2, 1.6, 0),
            (0.36, 0.68, span + 1),
        )
    for end in (-1, 1):
        yield _cube(
            "stand_a" if end == -1 else "stand_b",
            "base",
            (0, 0.7, end * (span / 2 - 0.4)),
            (width, 1.4, 0.64),
        )
    for i in range(count):
        yield _cube(
            f"slat_{i}",
            "trim",
            (0, 1.85, (i - (count - 1) / 2) * 1.5),
            (width - 0.35, 0.11, 0.46),
        )


def _sluice_weir(count, width):
    yield _cube("water", "trim", (0, 0.18, 0), (width, 0.36, 5.8))
    for side in (-1, 1):
        name = "west" if side == -1 else "east"
        x = side * (width / 2 + 0.48)
        yield _cube(f"bank_{name}", "base", (x, 0.82, 0), (1.0, 1.64, 5.8))
        yield _cube(f"upright_{name}", "base", (x, 2.65, 0), (0.72, 2.05, 0.76))
    yield _cube("crossbar", "base", (0, 3.8, 0), (width + 1.45, 0.47, 1.05))
    for i in range(count):
        yield _cube(
            f"board_{i}",
            "accent",
            (0, 1.4 + i * 2 / count, 0),
            (width, 2 / count, 0.32),
        )


def _amber_beetle(count, width):
    width *= 0.55
    yield _cube("body", "base", (0, 0.97, 0), (width, 1.33, 3.8))
    yield _cube("head", "trim", (0, 0.87, 2.11), (width * 0.72, 0.95, 1.03))
    for i in range(count):
        z = 1.28 - i * 2.6 / (count - 1)
        yield _cube(
            f"armor_{i}", "accent", (0, 1.61, z), (width * 1.1, 0.58, 3.1 / count)
        )
        for side in (-1, 1):
            identifier = f"leg_{'l' if side == -1 else 'r'}_{i}"
            yield _cube(
                identifier,
                "base",
                (side * (width / 2 + 0.37), 0.28, z),
                (0.92, 0.47, 0.28),
            )
    for side in (-1, 1):
        label = "left" if side == -1 else "right"
        yield _cube(
            f"antenna_{label}",
            "trim",
            (side * width * 0.22, 1.13, 2.85),
            (0.16, 0.17, 1.03),
        )
        yield _cube(
            f"tip_{label}",
            "accent",
            (side * width * 0.22, 1.13, 3.39),
            (0.28, 0.3, 0.28),
        )


PROCEDURAL = {
    "tide_marker": _tide_marker,
    "market_display": _market_display,
    "belt_transfer": _belt_transfer,
    "sluice_weir": _sluice_weir,
    "amber_beetle": _amber_beetle,
}
FEATURES = {
    "tide_marker": "level bands",
    "market_display": "display tiers",
    "belt_transfer": "spaced cross slats",
    "sluice_weir": "horizontal gate boards",
    "amber_beetle": "armor plates and the same number of leg pairs",
}


class PromptPlanner:
    """Retrieve an approved seed by category and generate reproducible plans."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.seed_root = self.root / "examples" / "seeds"
        entries = json.loads(
            (self.seed_root / "manifest.json").read_text(encoding="utf-8")
        )["seeds"]
        self.examples = {
            entry["id"]: entry
            for entry in entries
            if entry["family"].startswith("seed_")
        }
        if not all(
            any(entry["category"] == category for entry in self.examples.values())
            for category in TAXONOMY
        ):
            raise ValueError(
                "The seed manifest must provide an approved example for each category."
            )
        self.rules = (
            (self.root / "spec" / "dsl-v0.1.md")
            .read_text(encoding="utf-8")
            .split("## Limits", 1)[0]
        )
        self.coordinates = (
            (self.root / "spec" / "dsl-requirements.md")
            .read_text(encoding="utf-8")
            .split("## Scene and units", 1)[1]
            .split("For texture extensions", 1)[0]
        )

    def batch(
        self, count: int, seed: int, *, mode: str = "teacher"
    ) -> list[CandidatePlan]:
        if (
            type(count) is not int
            or not 1 <= count <= MAX_BATCH
            or mode not in {"teacher", "procedural"}
        ):
            raise ValueError("Provide a valid mode and between 1 and 100 candidates.")
        rng = random.Random(seed)
        categories = list(TAXONOMY)
        rng.shuffle(categories)
        results = []
        for i in range(count):
            category = categories[i % len(categories)]
            family, subject = TAXONOMY[category]
            count_parts = rng.choice((2, 3, 4))
            width = rng.choice((3, 3.5, 4, 4.5, 5))
            style = rng.choice(tuple(PALETTES))
            colors = PALETTES[style]
            example = rng.choice(
                sorted(
                    entry["id"]
                    for entry in self.examples.values()
                    if entry["category"] == category
                )
            )
            prompt = (
                f"Make {subject}. Include exactly {count_parts} {FEATURES[family]}. "
                f"Use an overall reference width of about {width:g} units for the main structure. "
                f"Use {colors[0]} as the base color, {colors[1]} for trim, and {colors[2]} for accents."
            )
            if mode == "teacher" and category in REPAIR_RECIPES:
                prompt += "\n" + REPAIR_RECIPES[category]
                if family == "belt_transfer":
                    prompt += (
                        " Keep the belt and slats horizontal and aligned with the scene axes. "
                        "Name the belt cuboid belt and the slat cuboids slat_1 through "
                        f"slat_{count_parts}. Match each slat bottom Y to the belt top Y."
                    )
            source = None
            if mode == "procedural":
                records = [
                    f"material {name} {color}"
                    for name, color in zip(
                        ("base", "trim", "accent"), colors, strict=True
                    )
                ]
                source = (
                    "\n".join(
                        [
                            "scene 0.1",
                            *records,
                            "group assembly",
                            *PROCEDURAL[family](count_parts, width),
                        ]
                    )
                    + "\n"
                )
            sig = hashlib.sha256(
                f"{PROMPT_REVISION}:{mode}:{seed}:{i}".encode()
            ).hexdigest()[:24]
            results.append(
                CandidatePlan(
                    f"candidate_{sig}",
                    mode,
                    category,
                    f"factory_{family}",
                    PROMPT_REVISION,
                    count_parts,
                    style,
                    prompt,
                    example,
                    f"{mode}:{PROMPT_REVISION}:{family}",
                    source,
                )
            )
        return results

    def teacher_system(self, plan: CandidatePlan) -> str:
        entry = self.examples[plan.seed_example]
        if (
            entry["category"] != plan.category
            or Path(entry["source"]).name != entry["source"]
        ):
            raise ValueError(
                "The selected example is outside the approved category or seed folder."
            )
        sample = (self.seed_root / entry["source"]).read_text(encoding="utf-8")
        return (
            "Return only plain v0.1 DSL records, with the scene header and no Markdown or prose. "
            "Use the approved example to see the encoding. Design the requested object independently.\n\n"
            + self.rules
            + "\nShared scene semantics:\n"
            + self.coordinates
            + "\nApproved syntax example:\n"
            + sample
        )
