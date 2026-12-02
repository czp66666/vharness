import json

import pytest

from vharness.cli import main
from vharness.config import Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, workspace):
    for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    for suffix in ("PROVIDER", "API_KEY", "BASE_URL", "MODEL", "TIMEOUT_SECONDS", "MAX_RETRIES", "MAX_TOKENS"):
        monkeypatch.delenv(f"VHARNESS_{suffix}", raising=False)
    monkeypatch.setenv("VHARNESS_WORKSPACE_ROOT", str(workspace))


def test_doctor_masks_key(monkeypatch, workspace, capsys):
    monkeypatch.setenv("VHARNESS_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-secret")
    assert main(["doctor"]) == 0
    captured = capsys.readouterr()
    for text in ("Python:", "Pillow:", "MCP:", "Provider: gemini", "Model: gemini-2.5-flash",
                 "https://generativelanguage.googleapis.com/v1beta", "API key: set", str(workspace)):
        assert text in captured.out
    assert "unit-test-secret" not in captured.out + captured.err


def test_environment_settings_precedence(monkeypatch, workspace):
    monkeypatch.setenv("OPENAI_API_KEY", "fallback")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:9999/v1/")
    monkeypatch.setenv("VHARNESS_TIMEOUT_SECONDS", "7.5")
    monkeypatch.setenv("VHARNESS_MAX_RETRIES", "0")
    monkeypatch.setenv("VHARNESS_MAX_TOKENS", "100")
    current = Settings.from_env()
    assert current.model == "gpt-4o-mini"
    assert current.base_url == "http://localhost:9999/v1"
    assert current.api_key.get_secret_value() == "fallback"
    assert (current.timeout_seconds, current.max_retries, current.max_tokens) == (7.5, 0, 100)
    monkeypatch.setenv("VHARNESS_API_KEY", "override")
    monkeypatch.setenv("VHARNESS_BASE_URL", "http://localhost:8888/v1")
    monkeypatch.setenv("VHARNESS_MODEL", "model-override")
    current = Settings.from_env(workspace.parent)
    assert current.api_key.get_secret_value() == "override"
    assert current.base_url == "http://localhost:8888/v1"
    assert (current.workspace_root, current.model) == (workspace.parent, "model-override")


@pytest.mark.parametrize(("args", "key"), [
    (["grep", "target.png", "labels"], "matches"),
    (["inspect", "target.png", "--format", "text", "--bbox", "0", "0", "500", "500"], "typography"),
    (["align", "target.png", "test"], "match"),
    (["transcribe", "target.png", "render.png", "--mode", "3d", "--azimuths", "25", "200"], "structure"),
    (["diff", "target.png", "render.png", "--mode", "pairwise"], "mismatches"),
])
def test_cli_calls_mock_provider(monkeypatch, capsys, args, key):
    monkeypatch.setenv("VHARNESS_PROVIDER", "mock")
    assert main(["call", *args]) == 0
    captured = capsys.readouterr()
    assert key in json.loads(captured.out)
    assert "\n  " in captured.out
    assert not captured.err


def test_cli_reports_call_error(monkeypatch, capsys):
    monkeypatch.setenv("VHARNESS_PROVIDER", "mock")
    assert main(["call", "grep", "../outside.png", "labels"]) == 1
    captured = capsys.readouterr()
    assert "strictly inside" in captured.err
    assert not captured.out


def test_cli_serve_wires_options(monkeypatch, workspace):
    seen = []
    monkeypatch.setenv("VHARNESS_PROVIDER", "mock")
    monkeypatch.setattr("vharness.server.run_server", lambda settings, **kwargs: seen.append((settings, kwargs)))
    assert main(["serve", "--transport", "sse", "--host", "localhost", "--port", "7654",
                 "--workspace-root", str(workspace.parent), "--freestyle"]) == 0
    settings, options = seen[0]
    assert settings.workspace_root == workspace.parent
    assert options == {"transport": "sse", "host": "localhost", "port": 7654, "include_freestyle": True}


async def test_gemini_ignores_openai_base_url(monkeypatch, workspace):
    import httpx
    from vharness.backend import GeminiRestBackend

    monkeypatch.setenv("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("VHARNESS_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret")
    current = Settings.from_env()
    assert current.base_url == "https://generativelanguage.googleapis.com/v1beta"

    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.headers.get("x-goog-api-key") == "gem-secret"
        return httpx.Response(200, json={
            "candidates": [{"index": 0, "finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}],
        })

    backend = GeminiRestBackend(current, transport=httpx.MockTransport(handler))
    await backend.complete([{"role": "user", "content": "hi"}], max_tokens=16)
    assert seen_urls == ["https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"]


def test_cli_serve_rejects_non_loopback_http(monkeypatch, capsys):
    monkeypatch.setenv("VHARNESS_PROVIDER", "mock")
    assert main(["serve", "--transport", "streamable-http", "--host", "0.0.0.0"]) == 1
    captured = capsys.readouterr()
    assert "loopback" in captured.err
    assert not captured.out
