"""Run a bounded text-to-DSL baseline against an existing inference service."""

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bbgen_validator import validate_source

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "benchmarks" / "text_to_dsl" / "v0.1"
MAX_CASES = 100
MAX_TOKENS = 4096
TIMEOUT = 120


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request_payload(api, model, prompt, system, smoke):
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    body = {"model": model, "messages": messages, "stream": False}
    if api == "ollama":
        body["think"] = False
        body["keep_alive"] = 0 if smoke else "5m"
        body["options"] = {
            "temperature": 0,
            "num_predict": MAX_TOKENS,
            "num_ctx": 8192,
            "presence_penalty": 0,
        }
    else:
        body.update(
            temperature=0,
            max_tokens=MAX_TOKENS,
            chat_template_kwargs={"enable_thinking": False},
        )
    return body


def _completion(api, data):
    if api == "ollama":
        return (
            data["message"]["content"],
            data.get("done_reason"),
            {
                "input_tokens": data.get("prompt_eval_count"),
                "output_tokens": data.get("eval_count"),
            },
        )
    choice = data["choices"][0]
    return (
        choice["message"].get("content") or "",
        choice["finish_reason"],
        data.get("usage"),
    )


def _run_case(opener, endpoint, headers, api, payload, case_id):
    start = time.monotonic()
    result = {"id": case_id}
    request = Request(endpoint, data=json.dumps(payload).encode(), headers=headers)
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read(1_000_000))
        content, finish, usage = _completion(api, data)
        result.update(
            content=content,
            finish_reason=finish,
            usage=usage,
            resolved_model=data.get("model"),
        )
        if finish == "stop":
            report = validate_source(content)
            result.update(
                status="valid" if report.valid else "invalid",
                validation=report.to_dict(),
            )
        else:
            result["status"] = "truncated" if finish == "length" else "incomplete"
    except HTTPError as error:
        result.update(status="provider_error", http_status=error.code)
        error.close()
    except (
        OSError,
        URLError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as error:
        result.update(status="provider_error", error_type=type(error).__name__)
    result["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", choices=("ollama", "openai"), required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--model-revision", help="Pinned weight, image, or registry digest"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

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
    endpoint = args.base_url.rstrip("/") + (
        "/api/chat" if args.api == "ollama" else "/chat/completions"
    )
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("BBGEN_BASELINE_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"

    manifest_text = (
        SUITE / ("smoke.json" if args.smoke else "manifest.json")
    ).read_bytes()
    system_text = (SUITE / "system.txt").read_bytes()
    cases = json.loads(manifest_text)["cases"]
    if len(cases) > MAX_CASES:
        parser.error(f"Maximum baseline suite size is {MAX_CASES} cases.")
    system = system_text.decode()
    settings = _request_payload(args.api, args.model, "", system, args.smoke)
    del settings["messages"]
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    metadata = {
        "git_commit": revision,
        "dsl_version": "0.1",
        "api": args.api,
        "model_revision": args.model_revision,
        "mode": "smoke" if args.smoke else "benchmark_validation",
        "manifest_sha256": hashlib.sha256(manifest_text).hexdigest(),
        "prompt_sha256": hashlib.sha256(system_text).hexdigest(),
        "settings": settings,
        "case_count": len(cases),
        "socket_timeout_seconds": TIMEOUT,
    }
    opener = build_opener(_NoRedirect)
    errors = 0
    with args.output.open("x", encoding="utf-8") as output:
        print(json.dumps(metadata), file=output, flush=True)
        if not args.smoke:
            warmup = json.loads((SUITE / "smoke.json").read_bytes())["cases"][0]
            payload = _request_payload(
                args.api, args.model, warmup["prompt"], system, False
            )
            result = _run_case(
                opener, endpoint, headers, args.api, payload, warmup["id"]
            )
            print(json.dumps({"kind": "warmup"} | result), file=output, flush=True)
            if result["status"] == "provider_error":
                return 1
        for case in cases:
            payload = _request_payload(
                args.api, args.model, case["prompt"], system, args.smoke
            )
            result = _run_case(opener, endpoint, headers, args.api, payload, case["id"])
            print(json.dumps(result, allow_nan=False), file=output, flush=True)
            print(case["id"], result["status"], flush=True)
            errors += result["status"] == "provider_error"
            if result.get("http_status") in {400, 401, 403, 404, 429}:
                break
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
