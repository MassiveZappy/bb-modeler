"""Run the fixed paired syntax experiment against an OpenAI-compatible API."""

import argparse
import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from check_candidate import evaluate

ROOT = Path(__file__).resolve().parent
MAX_TOKENS = 2048
TIMEOUT = 120
TEMPERATURE = 0


class NoRedirect(HTTPRedirectHandler):
    """Keep authenticated requests on the explicitly configured endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def instructions(encoding):
    requirements = (ROOT.parents[1] / "dsl-requirements.md").read_text()
    protocol = (ROOT / "protocol.md").read_text()
    headings = {
        "json": ("## Candidate A", "## Candidate B"),
        "lines": ("## Candidate B", "## Trial design"),
    }
    start, end = headings[encoding]
    # Drop only the final Markdown example link, preserving bracketed vectors.
    section = protocol.split(start, 1)[1].split(end, 1)[0].split("\n", 1)[1]
    section = section.split("\n[", 1)[0]
    rules = requirements.split("## Scene and units", 1)[1].split(
        "## Worked example", 1
    )[0]
    example = (ROOT / f"case.{encoding}").read_text().strip()
    return (
        "Generate one editable asset with the scene semantics below. "
        "Follow the requested encoding and return only its records.\n\n"
        f"Shared scene rules:\n{rules.strip()}\n\n"
        f"Encoding:\n{section.strip()}\n\n"
        f"Example output:\n{example}"
    )


def generate(opener, endpoint, key, payload, encoding):
    request = Request(
        endpoint,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    start = time.monotonic()
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read(1_000_000))
        choice = data["choices"][0]
        content = choice["message"].get("content") or ""
        if not isinstance(content, str):
            raise TypeError("Expected textual completion")
        finish = choice["finish_reason"]
        result = {
            "finish_reason": finish,
            "resolved_model": data.get("model"),
            "usage": data.get("usage"),
            "output": content,
            "elapsed_seconds": round(time.monotonic() - start, 3),
        }
        if finish == "stop":
            result.update(evaluate(content, encoding))
        else:
            result["status"] = "truncated" if finish == "length" else "incomplete"
        return result
    except HTTPError as error:
        error.close()
        return {"status": "http_error", "http_code": error.code}
    except (
        OSError,
        URLError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as error:
        return {"status": "provider_error", "error_type": type(error).__name__}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", required=True, help="OpenAI-compatible API base URL"
    )
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--disable-thinking",
        action="store_true",
        help="Send chat_template_kwargs.enable_thinking=false",
    )
    args = parser.parse_args()
    key = os.environ.get("BBGEN_TEACHER_API_KEY")
    if not key:
        parser.error("Set BBGEN_TEACHER_API_KEY in the environment.")
    url = urlsplit(args.base_url)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
    ):
        parser.error(
            "Provide an HTTP(S) API base URL without credentials or query parameters."
        )
    endpoint = args.base_url.rstrip("/") + "/chat/completions"
    prompts = json.loads((ROOT / "prompts.json").read_text())
    if len(prompts) != 24 or len({prompt["id"] for prompt in prompts}) != 24:
        parser.error("Expected the 24 unique task IDs for this trial.")
    system = {encoding: instructions(encoding) for encoding in ("json", "lines")}
    settings = {
        "model": args.model,
        "max_tokens": MAX_TOKENS,
        "temperature": TEMPERATURE,
    }
    if args.disable_thinking:
        settings["chat_template_kwargs"] = {"enable_thinking": False}
    opener = build_opener(NoRedirect)
    with args.output.open("x", encoding="utf-8") as output:
        print(
            json.dumps({"settings": settings, "timeout_seconds": TIMEOUT}),
            file=output,
            flush=True,
        )
        for index, task in enumerate(prompts):
            encodings = ("json", "lines") if index % 2 == 0 else ("lines", "json")
            for encoding in encodings:
                payload = settings | {
                    "messages": [
                        {"role": "system", "content": system[encoding]},
                        {"role": "user", "content": task["prompt"]},
                    ],
                    "stream": False,
                }
                result = generate(opener, endpoint, key, payload, encoding)
                record = {"id": task["id"], "encoding": encoding} | result
                print(json.dumps(record, allow_nan=False), file=output, flush=True)
                print(task["id"], encoding, result["status"], flush=True)
                if result.get("http_code") in {400, 401, 403, 404, 429}:
                    return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
