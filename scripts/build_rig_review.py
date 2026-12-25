"""Build the editable projects and a local review sheet for a batch of rigs."""

import argparse
import json
from html import escape
from pathlib import Path

from build_rig_proofs import build


def review_sheet(entries):
    cards = []
    for entry in entries:
        stem = escape(entry["name"], quote=True)
        title = escape(entry["name"].replace("_", " ").title())
        checks = escape(entry["review_check"])
        controls = []
        for name, joint in entry["joints"].items():
            axis = escape(joint["axis"])
            if joint.get("channel") == "translation":
                delta = joint["pose"] - joint["rest"]
                action = f"Move {axis} by {delta:+g} grid units from rest"
            else:
                action = f"Rotate {axis} from {joint['rest']:g}° to {joint['pose']:g}°"
            controls.append(f"<li><code>{escape(name)}</code> · {action}</li>")
        figures = "".join(
            f'<figure><img src="{stem}-{state}.png" alt="{title}, {state}">'
            f'<figcaption><a href="{stem}-{state}.bbmodel">{label} Blockbench project</a>'
            "</figcaption></figure>"
            for state, label in (("rest", "Rest"), ("pose", "Posed reference"))
        )
        cards.append(
            f"<section><h2>{title}</h2><p>{checks}</p><ul>{''.join(controls)}</ul>"
            f'<div class="views">{figures}</div></section>'
        )
    return (
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blockbench rig review</title>
<style>
body {font: 16px/1.5 system-ui, sans-serif; max-width: 980px; margin: auto; padding: 24px;
background: #f8fafb; color: #152228;}
section {border-top: 1px solid #cdd7db; margin-top: 32px; padding-top: 12px;}
.views {display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,260px),1fr)); gap: 16px;}
figure {margin: 0;} img {display: block; width: 100%; background: #e4ebee;}
a {color: #154d78;} figcaption {padding: 8px 0;}
</style></head><body>
<h1>Blockbench rig review</h1>
<p>Check the rest model first. Report visual quality and motion separately.
For visual quality, check the silhouette, proportions, and required parts.
Then open the rest project in Edit mode, select the named groups in the
Outliner, and apply the listed rotations or moves. Name any joint that
detaches, clips, or carries the wrong part.</p>
"""
        + "\n".join(cards)
        + "\n</body></html>\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    entries = json.loads((args.source_dir / "manifest.json").read_text())["scenes"]
    build(args.output, args.source_dir)
    (args.output / "review.html").write_text(review_sheet(entries), encoding="utf-8")


if __name__ == "__main__":
    main()
