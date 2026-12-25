"""Bounded OpenAI-compatible teacher requests for text asset generation."""

import base64
import json
import logging
import math
import os
import time
from dataclasses import dataclass
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

LOGGER = logging.getLogger(__name__)
RESPONSE_LIMIT = 1024 * 1024
MAX_TOKENS = 4096
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}


class TeacherRequestError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True, slots=True)
class TeacherSettings:
    base_url: str
    model: str
    socket_timeout: float = 60.0
    min_interval: float = 0.5
    disable_thinking: bool = True

    def __post_init__(self):
        url = urlsplit(self.base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
        ):
            raise ValueError(
                "Use a configured HTTP(S) teacher endpoint without URL credentials."
            )
        if (
            not self.model
            or len(self.model) > 256
            or not all(32 <= ord(c) < 127 for c in self.model)
        ):
            raise ValueError("Provide the allowed printable teacher model ID.")
        if not math.isfinite(self.socket_timeout) or not 0 < self.socket_timeout <= 120:
            raise ValueError(
                "Teacher socket timeout must be between zero and 120 seconds."
            )
        if not math.isfinite(self.min_interval) or not 0 <= self.min_interval <= 60:
            raise ValueError(
                "Teacher request interval must be between zero and 60 seconds."
            )


@dataclass(frozen=True, slots=True)
class TeacherAnswer:
    content: str
    model: str
    finish_reason: str
    elapsed_seconds: float
    input_tokens: int | None
    output_tokens: int | None


class TeacherClient:
    """Send serial requests to one configured endpoint and model."""

    def __init__(self, settings: TeacherSettings, *, api_key: str | None = None):
        self.settings = settings
        self._api_key = api_key
        self._opener = build_opener(ProxyHandler({}), _NoRedirect)
        self._lock = Lock()
        self._next_request = 0.0

    @classmethod
    def from_env(cls, *, socket_timeout: float = 60.0, min_interval: float = 0.5):
        try:
            url = os.environ["BBGEN_TEACHER_BASE_URL"]
            model = os.environ["BBGEN_TEACHER_MODEL"]
        except KeyError as error:
            raise ValueError(f"Missing teacher setting {error.args[0]}.") from error
        return cls(
            TeacherSettings(url, model, socket_timeout, min_interval),
            api_key=os.environ.get("BBGEN_TEACHER_API_KEY"),
        )

    def _json_request(self, route, payload=None):
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload, allow_nan=False).encode()
        start = time.monotonic()
        request = Request(
            self.settings.base_url.rstrip("/") + route, data=data, headers=headers
        )
        try:
            with self._lock:
                time.sleep(max(0, self._next_request - time.monotonic()))
                self._next_request = time.monotonic() + self.settings.min_interval
                with self._opener.open(
                    request, timeout=self.settings.socket_timeout
                ) as response:
                    raw = response.read(RESPONSE_LIMIT + 1)
            if len(raw) > RESPONSE_LIMIT:
                raise TeacherRequestError(
                    "Teacher response exceeded the size limit.", retryable=False
                )
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError("Expected a JSON object.")
        except HTTPError as error:
            status = error.code
            error.close()
            LOGGER.warning("Teacher %s returned HTTP %s", route, status)
            raise TeacherRequestError(
                f"Teacher returned HTTP {status}.",
                retryable=status in RETRYABLE_HTTP,
                status=status,
            ) from None
        except (OSError, URLError) as error:
            LOGGER.warning(
                "Teacher %s transport failure: %s", route, type(error).__name__
            )
            raise TeacherRequestError(
                "Teacher transport failure.", retryable=True
            ) from None
        except (UnicodeError, ValueError, RecursionError):
            raise TeacherRequestError(
                "Teacher returned malformed JSON.", retryable=False
            ) from None
        return result, time.monotonic() - start

    def probe(self) -> dict:
        data, elapsed = self._json_request("/models")
        models = data.get("data")
        if not isinstance(models, list):
            raise TeacherRequestError(
                "Teacher model listing is malformed.", retryable=False
            )
        for entry in models:
            if isinstance(entry, dict) and entry.get("id") == self.settings.model:
                return {
                    "model": self.settings.model,
                    "text": "available",
                    "vision": "unverified",
                    "elapsed_seconds": elapsed,
                }
        raise TeacherRequestError(
            "Configured teacher model is absent from the model listing.",
            retryable=False,
        )

    def generate(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 2048,
        temperature: float = 0,
        images: tuple[bytes, ...] = (),
    ) -> TeacherAnswer:
        if (
            type(max_tokens) is not int
            or not 1 <= max_tokens <= MAX_TOKENS
            or not math.isfinite(temperature)
            or not 0 <= temperature <= 2
            or not system
            or not user
            or len(system) + len(user) > 65536
        ):
            raise ValueError(
                "Teacher generation exceeds the configured input or output limits."
            )
        if (
            len(images) > 3
            or sum(map(len, images)) > 1024 * 1024
            or any(not image.startswith(b"\x89PNG\r\n\x1a\n") for image in images)
        ):
            raise ValueError("Provide up to three PNG renders totaling at most 1 MiB.")
        content = user
        if images:
            content = [{"type": "text", "text": user}] + [
                {
                    "type": "image_url",
                    "image_url": {
                        "url": "data:image/png;base64,"
                        + base64.b64encode(image).decode("ascii")
                    },
                }
                for image in images
            ]
        body = {
            "model": self.settings.model,
            "stream": False,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        }
        if self.settings.disable_thinking:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        data, elapsed = self._json_request("/chat/completions", body)
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
            finish = choice["finish_reason"]
            if not isinstance(content, str) or not isinstance(finish, str):
                raise TypeError
            if data.get("model") != self.settings.model:
                raise TeacherRequestError(
                    "Teacher response used an unexpected model ID.", retryable=False
                )
            usage = data.get("usage") or {}
            if not isinstance(usage, dict):
                raise TypeError
        except (KeyError, IndexError, TypeError):
            raise TeacherRequestError(
                "Teacher completion is malformed.", retryable=False
            ) from None
        tokens = [usage.get(field) for field in ("prompt_tokens", "completion_tokens")]
        tokens = [
            value if type(value) is int and value >= 0 else None for value in tokens
        ]
        LOGGER.info(
            "Teacher model=%s status=%s elapsed=%.3f",
            self.settings.model,
            "complete" if finish == "stop" else "incomplete",
            elapsed,
        )
        return TeacherAnswer(content, self.settings.model, finish, elapsed, *tokens)
