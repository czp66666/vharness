import json

import httpx
import pytest

from vharness.actions import VisionActions
from vharness.backend import GeminiRestBackend, OpenAICompatBackend, completion_text
from vharness.config import Settings
from vharness.imaging import encode_image, load_image


async def test_openai_request_payload(workspace):
    settings = Settings(provider="openai", base_url="https://api.example.invalid/api/v1/", model="vision-model",
                        api_key="unit-test-token", workspace_root=workspace, max_tokens=500)
    with load_image("target.png", workspace) as image:
        data_uri = encode_image(image)

    def handle(request):
        assert str(request.url) == "https://api.example.invalid/api/v1/chat/completions"
        assert request.method == "POST"
        assert request.headers["Authorization"] == "Bearer unit-test-token"
        payload = json.loads(request.content)
        assert payload["model"] == "vision-model"
        assert payload["max_tokens"] == 500
        message, = payload["messages"]
        assert message["role"] == "user"
        assert message["content"][0]["type"] == "text"
        assert message["content"][0]["text"].startswith("This is a 80x40px image.")
        assert message["content"][1] == {"type": "image_url", "image_url": {"url": data_uri}}
        return httpx.Response(200, json={"choices": [{"message": {"content": "[]"}}]})

    backend = OpenAICompatBackend(settings, transport=httpx.MockTransport(handle))
    assert (await VisionActions(settings, backend).grep("target.png", "a"))["matches"] == []


async def test_gemini_request_payload(workspace):
    settings = Settings(provider="gemini", model="models/test-vision", api_key="unit-test-token",
                        workspace_root=workspace)
    with load_image("target.png", workspace) as image:
        data = encode_image(image).split(",")[1]

    def handle(request):
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/models/test-vision:generateContent"
        assert request.headers["x-goog-api-key"] == "unit-test-token"
        assert "authorization" not in request.headers
        assert json.loads(request.content) == {
            "contents": [
                {"role": "model", "parts": [{"text": "Earlier answer"}]},
                {"role": "user", "parts": [
                    {"text": "Compare this"},
                    {"inlineData": {"mimeType": "image/png", "data": data}},
                ]},
            ],
            "systemInstruction": {"parts": [{"text": "Reply briefly"}]},
            "generationConfig": {"maxOutputTokens": 256},
        }
        return httpx.Response(200, json={
            "responseId": "test-completion", "modelVersion": "test-vision",
            "candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"text": "private thought", "thought": True}, {"text": "Looks "}, {"text": "similar."},
            ]}}],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4, "totalTokenCount": 14},
        })

    backend = GeminiRestBackend(settings, transport=httpx.MockTransport(handle))
    result = await VisionActions(settings, backend).raw_mllm_call([
        {"role": "system", "content": "Reply briefly"},
        {"role": "assistant", "content": "Earlier answer"},
        {"role": "user", "content": [{"type": "text", "text": "Compare this"},
                                     {"type": "image_url", "image_url": {"url": "target.png"}}]},
    ], max_tokens=256)
    assert result["id"] == "test-completion"
    assert completion_text(result) == "Looks similar."
    assert result["choices"][0]["finish_reason"] == "stop"
    assert result["usage"] == {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}


async def test_retries_429_5xx_and_network_errors(monkeypatch):
    delays = []
    statuses = iter([429, 503, None, 200])

    async def sleep(delay):
        delays.append(delay)

    def handle(request):
        assert "authorization" not in request.headers
        status = next(statuses)
        if status is None:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(status, json={"choices": [{"message": {"content": "success"}}]})

    monkeypatch.setattr("vharness.backend.asyncio.sleep", sleep)
    backend = OpenAICompatBackend(Settings(max_retries=3), transport=httpx.MockTransport(handle))
    assert completion_text(await backend.complete([{"role": "user", "content": "test"}], max_tokens=5)) == "success"
    assert delays == [0.5, 1.0, 2.0]


@pytest.mark.parametrize("status,attempt_limit", [(401, 1), (429, 3), (502, 3)])
async def test_http_error_retry_limit_and_redaction(monkeypatch, status, attempt_limit):
    requests = []

    async def sleep(_delay):
        return None

    def handle(request):
        requests.append(request)
        return httpx.Response(status, text="unit-test-token")

    monkeypatch.setattr("vharness.backend.asyncio.sleep", sleep)
    backend = OpenAICompatBackend(Settings(api_key="unit-test-token"), transport=httpx.MockTransport(handle))
    with pytest.raises(ValueError, match=f"HTTP {status}") as failure:
        await backend.complete([{"role": "user", "content": "test"}], max_tokens=5)
    assert len(requests) == attempt_limit
    assert "unit-test-token" not in str(failure.value)
