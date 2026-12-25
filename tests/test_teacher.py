import json
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest
from bbgen_factory.teacher import TeacherClient, TeacherRequestError, TeacherSettings


class FakeOpener:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return BytesIO(response)


def client_with(*responses):
    client = TeacherClient(
        TeacherSettings("http://example.test/v1", "teacher", min_interval=0),
        api_key="fixture-credential",
    )
    client._opener = FakeOpener(responses)
    return client


def test_teacher_probe_and_bounded_generation():
    client = client_with(
        b'{"data":[{"id":"teacher"}]}',
        b'{"model":"teacher","choices":[{"message":{"content":"scene 0.1"},'
        b'"finish_reason":"stop"}],"usage":{"prompt_tokens":4,"completion_tokens":3}}',
    )
    assert client.probe()["vision"] == "unverified"
    result = client.generate("DSL only", "A cube.", max_tokens=32)
    assert (result.finish_reason, result.input_tokens, result.output_tokens) == (
        "stop",
        4,
        3,
    )
    request, timeout = client._opener.requests[1]
    assert request.full_url.endswith("/chat/completions")
    assert request.headers["Authorization"] == "Bearer fixture-credential"
    body = json.loads(request.data)
    assert body["max_tokens"] == 32
    assert not body["stream"]
    assert timeout == 60


@pytest.mark.parametrize(
    ("response", "retryable"),
    [
        (URLError("network failure"), True),
        (b"invalid JSON", False),
        (b'{"choices":[]}', False),
        (
            b'{"model":"wrong-model","choices":[{"message":{"content":"a"},"finish_reason":"stop"}]}',
            False,
        ),
    ],
)
def test_teacher_failures_classify_transport_and_malformed_responses(
    response, retryable
):
    with pytest.raises(TeacherRequestError) as failed:
        client_with(response).generate("DSL only", "A cube.")
    assert failed.value.retryable is retryable


def test_http_rate_limit_logs_status_without_the_credential(caplog):
    failure = HTTPError(
        "http://example.test/v1/chat/completions", 429, "rate limit", {}, BytesIO()
    )
    with pytest.raises(TeacherRequestError) as result:
        client_with(failure).generate("DSL only", "A cube.")
    assert result.value.status == 429 and result.value.retryable
    assert "429" in caplog.text
    assert "fixture-credential" not in caplog.text
    assert "A cube." not in caplog.text


def test_teacher_attaches_pngs_only_for_vision_requests():
    response = (
        b'{"model":"teacher","choices":[{"message":{"content":"scene 0.1"},'
        b'"finish_reason":"stop"}]}'
    )
    client = client_with(response, response)
    png = b"\x89PNG\r\n\x1a\nfixture"
    client.generate("DSL only", "Repair candidate.", images=(png, png, png))
    client.generate("DSL only", "Repair candidate.")
    vision, text = [
        json.loads(request.data)["messages"][-1]["content"]
        for request, _ in client._opener.requests
    ]
    assert vision[0] == {"type": "text", "text": text}
    assert len(vision) == 4
    assert all(
        image["image_url"]["url"].startswith("data:image/png;base64,")
        for image in vision[1:]
    )
    with pytest.raises(ValueError, match="up to three PNG"):
        client.generate("DSL only", "Repair candidate.", images=(b"invalid",))
