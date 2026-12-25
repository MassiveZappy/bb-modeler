"""Serve the human review dashboard on the loopback interface."""

import argparse
import hmac
import re
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bbgen_dataset import (
    AssetConflictError,
    AssetIntegrityError,
    AssetState,
    AssetStore,
)

from . import RUBRIC, submit_review
from .dashboard import candidate_page, queue_page

ASSET_ROUTE = re.compile(r"/asset/([a-z][a-z0-9_]{0,95})/([1-9][0-9]{0,8})")
ARTIFACT_ROUTE = re.compile(
    r"/artifact/([a-z][a-z0-9_]{0,95})/([1-9][0-9]{0,8})/"
    r"(model\.bbmodel|renders/(?:front|back|right|left|top|three-quarter)\.png)"
)
LOCAL_HOST = re.compile(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?")
PAGE_SIZE = 24
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
}


class ReviewServer(ThreadingHTTPServer):
    def __init__(self, port, store):
        self.store = store
        self.csrf = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), ReviewHandler)


class ReviewHandler(BaseHTTPRequestHandler):
    def _send(self, status, body, kind="text/plain; charset=utf-8", extras=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (SECURITY_HEADERS | (extras or {})).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        if LOCAL_HOST.fullmatch(self.headers.get("Host", "")):
            return True
        self._send(HTTPStatus.FORBIDDEN, "Use the loopback dashboard address.")
        return False

    def _page(self, page):
        self._send(HTTPStatus.OK, page, "text/html; charset=utf-8")

    def _queue(self, query):
        state = AssetState(query.get("state", ["pending_review"])[0])
        category = query.get("category", [""])[0]
        page = int(query.get("page", ["1"])[0])
        if not 1 <= page <= 1000:
            raise ValueError("Page number out of range.")
        records = self.server.store.list_current(
            state=state,
            category=category or None,
            limit=PAGE_SIZE,
            offset=(page - 1) * PAGE_SIZE,
        )
        categories = sorted(
            {asset.category for asset in self.server.store.list_current()}
        )
        self._page(queue_page(records, state, category, categories, page))

    def do_GET(self):
        if not self._local():
            return
        try:
            target = urlsplit(self.path)
            query = parse_qs(target.query, max_num_fields=8)
            if target.path == "/":
                self._queue(query)
                return
            if target.path in {"/style.css", "/review.js"}:
                resource = files("bbgen_reviewer").joinpath(
                    target.path.removeprefix("/")
                )
                kind = "text/css" if target.path.endswith(".css") else "text/javascript"
                self._send(HTTPStatus.OK, resource.read_bytes(), kind)
                return
            if match := ASSET_ROUTE.fullmatch(target.path):
                store = self.server.store
                asset = store.get(match[1], int(match[2]))
                candidates = store.list_current(state=AssetState.PENDING_REVIEW)
                compare_key = query.get("compare", [""])[0]
                compare = None
                if compare_key:
                    selected = ASSET_ROUTE.fullmatch(f"/asset/{compare_key}")
                    if selected is None:
                        raise ValueError("Invalid comparison candidate.")
                    compare = store.get(selected[1], int(selected[2]))
                self._page(
                    candidate_page(store, asset, candidates, compare, self.server.csrf)
                )
                return
            if match := ARTIFACT_ROUTE.fullmatch(target.path):
                store = self.server.store
                asset = store.get(match[1], int(match[2]))
                name = match[3]
                data = store.read_artifact(asset, name)
                if name.endswith(".bbmodel"):
                    disposition = {
                        "Content-Disposition": f'attachment; filename="{asset.asset_id}.bbmodel"'
                    }
                    self._send(
                        HTTPStatus.OK, data, "application/octet-stream", disposition
                    )
                else:
                    self._send(HTTPStatus.OK, data, "image/png")
                return
            self._send(HTTPStatus.NOT_FOUND, "Page or artifact not found.")
        except KeyError:
            self._send(HTTPStatus.NOT_FOUND, "Candidate or artifact not found.")
        except ValueError as error:
            self._send(HTTPStatus.BAD_REQUEST, str(error))
        except AssetIntegrityError:
            self._send(
                HTTPStatus.CONFLICT, "Stored artifact failed its integrity check."
            )

    def do_POST(self):
        if not self._local():
            return
        if self.path != "/review":
            self._send(HTTPStatus.NOT_FOUND, "Page not found.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < length <= 16_384
                or self.headers.get_content_type()
                != "application/x-www-form-urlencoded"
            ):
                raise ValueError("Provide a bounded review form.")
            data = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=16)
            if not hmac.compare_digest(
                data.get("token", [""])[0].encode(), self.server.csrf.encode()
            ):
                self._send(
                    HTTPStatus.FORBIDDEN, "Review token expired. Reload the candidate."
                )
                return
            ratings = {name: int(data[name][0]) for name in RUBRIC if name in data}
            review_args = {
                key: data.get(key, [""])[0]
                for key in ("decision", "reviewer", "comment")
            }
            submit_review(
                self.server.store,
                data["asset_id"][0],
                int(data["version"][0]),
                int(data["revision"][0]),
                ratings=ratings,
                **review_args,
            )
        except (KeyError, ValueError) as error:
            self._send(HTTPStatus.BAD_REQUEST, str(error))
            return
        except AssetConflictError as error:
            self._send(HTTPStatus.CONFLICT, str(error))
            return
        self._send(HTTPStatus.SEE_OTHER, "", extras={"Location": "/"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    with ReviewServer(args.port, AssetStore(args.assets)) as server:
        print(
            f"Review dashboard listening on http://127.0.0.1:{server.server_port}",
            flush=True,
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
