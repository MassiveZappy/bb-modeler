"""Loopback dashboard for blinded paired repair reviews."""

import argparse
import hmac
import json
import os
import re
import secrets
import tempfile
from html import escape
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .__main__ import ReviewHandler
from .dashboard import _wrap

PAIR = re.compile(r"pair-[0-9]{2}")
IMAGE = re.compile(r"/(pair-[0-9]{2})/(original|a|b)/(front|right|three-quarter)\.png")
VIEWS = ("front", "right", "three-quarter")


def pairs(root):
    return sorted(
        folder
        for folder in root.iterdir()
        if PAIR.fullmatch(folder.name) and (folder / "comparison.json").is_file()
    )


def pair_page(root, pair, token):
    folder = root / pair
    comparison = json.loads((folder / "comparison.json").read_text())
    panels = []
    for label, title in (
        ("original", "Original"),
        ("a", "Repair A"),
        ("b", "Repair B"),
    ):
        figures = "".join(
            f'<figure><img src="/{pair}/{label}/{view}.png" alt="{title}, {view} view">'
            f"<figcaption>{view.title()}</figcaption></figure>"
            for view in VIEWS
            if (folder / label / "views" / f"{view}.png").is_file()
        )
        status = comparison["outcomes"].get(label, "")
        panels.append(
            f'<section class="model"><h2>{title}</h2>'
            f'<div class="views">{figures}</div>{escape(status) if not figures else ""}</section>'
        )
    if (folder / "vote.json").exists():
        form = "<p>Decision saved.</p>"
    else:
        form = f"""<section class="rubric"><h2>Decision</h2>
<form method="post" action="/{pair}">
<input type="hidden" name="token" value="{escape(token)}">
<label>Which repair better meets the prompt?
<select name="choice" required><option value="">Choose</option>
<option value="a">Repair A</option><option value="b">Repair B</option>
<option value="tie">Tie</option><option value="neither">Neither is usable</option>
</select></label>
<label>Defects fixed or introduced<textarea name="notes" maxlength="4000" rows="4"></textarea></label>
<button type="submit">Save blinded decision</button></form></section>"""
    return _wrap(
        pair,
        f'<a href="/">All comparisons</a><h1>{pair.title()}</h1>'
        f"<p>{escape(comparison['prompt'])}</p>{panels[0]}"
        f'<div class="panels comparison">{panels[1]}{panels[2]}</div>{form}',
    )


class VisionHandler(ReviewHandler):
    def do_GET(self):
        if not self._local():
            return
        path = urlsplit(self.path).path
        root = self.server.root
        if path in {"/style.css", "/review.js"}:
            return super().do_GET()
        try:
            if path == "/":
                links = "".join(
                    f'<li><a href="/{folder.name}">{folder.name.title()}</a>'
                    f"{' · Reviewed' if (folder / 'vote.json').exists() else ''}</li>"
                    for folder in pairs(root)
                )
                self._page(
                    _wrap(
                        "Blind repair trial",
                        "<h1>Blind repair trial</h1>"
                        "<p>Compare each repair against the prompt and original. "
                        "Look for corrected defects and new regressions.</p><ul>"
                        + links
                        + "</ul>",
                    )
                )
            elif match := IMAGE.fullmatch(path):
                self._send(
                    HTTPStatus.OK,
                    (
                        root / match[1] / match[2] / "views" / f"{match[3]}.png"
                    ).read_bytes(),
                    "image/png",
                )
            elif PAIR.fullmatch(path.removeprefix("/")):
                self._page(pair_page(root, path[1:], self.server.csrf))
            else:
                self._send(HTTPStatus.NOT_FOUND, "Not found.")
        except FileNotFoundError:
            self._send(HTTPStatus.NOT_FOUND, "Comparison or image not found.")

    def do_POST(self):
        if not self._local():
            return
        pair = self.path.removeprefix("/")
        folder = self.server.root / pair
        if not PAIR.fullmatch(pair) or not (folder / "comparison.json").is_file():
            self._send(HTTPStatus.NOT_FOUND, "Comparison not found.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < length <= 16384
                or self.headers.get_content_type()
                != "application/x-www-form-urlencoded"
            ):
                raise ValueError
            form = parse_qs(self.rfile.read(length).decode(), max_num_fields=3)
            if not hmac.compare_digest(
                form["token"][0].encode(), self.server.csrf.encode()
            ):
                self._send(HTTPStatus.FORBIDDEN, "Reload the comparison.")
                return
            choice = form["choice"][0]
            notes = form.get("notes", [""])[0].strip()
            if choice not in {"a", "b", "tie", "neither"} or len(notes) > 4000:
                raise ValueError
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=folder
            ) as staged:
                json.dump({"choice": choice, "notes": notes}, staged)
                staged.flush()
                os.link(staged.name, folder / "vote.json")
        except FileExistsError:
            self._send(HTTPStatus.CONFLICT, "A decision was already saved.")
            return
        except (KeyError, ValueError):
            self._send(HTTPStatus.BAD_REQUEST, "Invalid decision form.")
            return
        self._send(HTTPStatus.SEE_OTHER, "", extras={"Location": "/"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()
    if not args.trial.is_dir() or not 1 <= args.port <= 65535:
        parser.error("Provide an existing trial directory and a valid port.")
    with ThreadingHTTPServer(("127.0.0.1", args.port), VisionHandler) as server:
        server.root = args.trial.resolve()
        server.csrf = secrets.token_urlsafe(32)
        server.serve_forever()


if __name__ == "__main__":
    main()
