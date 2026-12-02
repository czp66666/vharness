"""Async multimodal backends with a shared chat completion contract."""

import asyncio
import json
import math
import re
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from . import prompts
from .config import Settings

Message = dict[str, Any]
Completion = dict[str, Any]


class VisionBackend(Protocol):
    async def complete(self, messages: list[Message], *, max_tokens: int) -> Completion:
        """Return a Chat Completions envelope with text in choices[].message.content."""
        ...


def _reject_constant(value: str) -> Any:
    raise ValueError(f"invalid JSON constant {value}")


def _parse_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON number is outside the finite float range")
    return number


_DECODER = json.JSONDecoder(parse_constant=_reject_constant, parse_float=_parse_float)
_FENCE = re.compile(r"^[ \t]*```(?:json)?[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*(?=\r?$)",
                    re.IGNORECASE | re.MULTILINE | re.DOTALL)
_ANNOTATION = re.compile(r"\[[A-Za-z][\w -]*\]")


def extract_json_payload(raw_text: str) -> Any:
    """Read JSON directly, inside a Markdown fence, or surrounded by prose."""
    source = raw_text.lstrip("\ufeff").strip()
    error = "model response does not contain valid JSON"
    try:
        return _DECODER.decode(source)
    except ValueError:
        pass
    fence = _FENCE.search(source)
    if fence:
        try:
            return _DECODER.decode(fence[1].strip())
        except ValueError:
            raise ValueError(error) from None
    for opening in re.finditer(r"[\[{]", source):
        try:
            value, _ = _DECODER.raw_decode(source, opening.start())
            return value
        except ValueError:
            if not _ANNOTATION.match(source, opening.start()):
                break
    raise ValueError(error)


def completion_text(completion: Completion) -> str:
    try:
        value = completion["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("vision backend returned no chat completion text") from None
    if not isinstance(value, str):
        raise ValueError("vision backend returned no chat completion text")
    return value


class _HTTPBackend:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    async def _post(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=self.settings.timeout_seconds, transport=self.transport) as client:
            for attempt in range(self.settings.max_retries + 1):
                try:
                    response = await client.post(url, headers=headers, json=payload)
                except httpx.InvalidURL:
                    raise ValueError("vision backend URL is invalid") from None
                except httpx.TransportError:
                    if attempt == self.settings.max_retries:
                        raise ValueError("vision backend request failed after network retries") from None
                else:
                    status = response.status_code
                    if response.is_success:
                        try:
                            result = response.json()
                        except ValueError:
                            raise ValueError("vision backend returned invalid HTTP JSON") from None
                        if not isinstance(result, dict):
                            raise ValueError("vision backend returned an unexpected HTTP JSON shape")
                        return result
                    if attempt == self.settings.max_retries or (status != 429 and not 500 <= status < 600):
                        raise ValueError(f"vision backend request failed (HTTP {status})")
                await asyncio.sleep(0.5 * 2 ** min(attempt, 5))
        raise RuntimeError("vision backend retry loop exhausted unexpectedly")


class OpenAICompatBackend(_HTTPBackend):
    async def complete(self, messages: list[Message], *, max_tokens: int) -> Completion:
        headers = {}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key.get_secret_value()}"
        return await self._post(
            f"{self.settings.base_url}/chat/completions", headers,
            {"model": self.settings.model, "messages": messages, "max_tokens": max_tokens},
        )


def _gemini_parts(content: str | list[dict]) -> list[dict]:
    if isinstance(content, str):
        return [{"text": content}]
    parts = []
    for part in content:
        if part["type"] == "text":
            parts.append({"text": part["text"]})
        elif part["type"] == "image_url":
            header, separator, data = part["image_url"]["url"].partition(",")
            mime = header.removeprefix("data:").removesuffix(";base64")
            if not separator or header not in {"data:image/png;base64", "data:image/jpeg;base64"} or not data:
                raise ValueError("Gemini images must be PNG or JPEG data URIs")
            parts.append({"inlineData": {"mimeType": mime, "data": data}})
        else:
            raise ValueError("unsupported Gemini message part")
    return parts


class GeminiRestBackend(_HTTPBackend):
    async def complete(self, messages: list[Message], *, max_tokens: int) -> Completion:
        if not self.settings.api_key:
            raise ValueError("Gemini requires VHARNESS_API_KEY or GEMINI_API_KEY")
        contents: list[dict] = []
        instructions: list[dict] = []
        for message in messages:
            parts = _gemini_parts(message["content"])
            role = message["role"]
            if role in {"system", "developer"}:
                if any("text" not in part for part in parts):
                    raise ValueError("Gemini system instructions must contain only text")
                instructions.extend(parts)
            elif role in {"user", "assistant"}:
                contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})
            else:
                raise ValueError("unsupported Gemini message role")
        if not contents:
            raise ValueError("Gemini requires a user or assistant message")
        payload: dict = {"contents": contents, "generationConfig": {"maxOutputTokens": max_tokens}}
        if instructions:
            payload["systemInstruction"] = {"parts": instructions}
        model = quote(self.settings.model.removeprefix("models/"), safe="")
        result = await self._post(
            f"{self.settings.base_url}/models/{model}:generateContent",
            {"x-goog-api-key": self.settings.api_key.get_secret_value()},
            payload,
        )
        return _gemini_completion(result, self.settings.model)


def _gemini_completion(result: dict, model: str) -> Completion:
    choices = []
    finish_reasons = {"STOP": "stop", "MAX_TOKENS": "length", "SAFETY": "content_filter"}
    try:
        for index, candidate in enumerate(result.get("candidates") or []):
            parts = (candidate.get("content") or {}).get("parts") or []
            text = [part["text"] for part in parts if isinstance(part.get("text"), str) and not part.get("thought")]
            if text:
                choice = _choice("".join(text), candidate.get("index", index))
                finish = candidate.get("finishReason")
                choice["finish_reason"] = finish_reasons.get(finish, finish)
                choices.append(choice)
        if not choices:
            raise ValueError("Gemini returned no generated text")
        envelope = {
            "id": result.get("responseId"),
            "object": "chat.completion",
            "model": result.get("modelVersion", model),
            "choices": choices,
        }
        if usage := result.get("usageMetadata"):
            envelope["usage"] = {
                "prompt_tokens": usage.get("promptTokenCount", 0),
                "completion_tokens": usage.get("candidatesTokenCount", 0),
                "total_tokens": usage.get("totalTokenCount", 0),
            }
    except (AttributeError, TypeError):
        raise ValueError("Gemini returned an unexpected completion shape") from None
    return envelope


def _choice(text: str, index: int = 0) -> dict:
    return {"index": index, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}


class MockBackend:
    """Deterministic sample responses for offline smoke testing."""

    async def complete(self, messages: list[Message], *, max_tokens: int) -> Completion:
        content = messages[0]["content"]
        prompt = content if isinstance(content, str) else next(
            (part["text"] for part in content if part["type"] == "text"), "",
        )
        text = "Mock vision response."
        if prompt.startswith(prompts.GREP.split("{w}")[0]) and "Find EVERY element" in prompt:
            text = '[{"category":"text","bbox":[100,200,800,900],"text":"Mock text","confidence":0.95}]'
        elif prompt == prompts.INSPECT_TEXT:
            text = ("Mock text\n[type] family: sans-geometric · weight: regular · width: normal"
                    " · slant: normal · text-colour: #123456")
        elif prompt == prompts.INSPECT_IMAGE:
            text = "A mock image with a rectangular shape."
        elif prompt.startswith(prompts.ALIGN.split("{{", 1)[0]):
            text = '{"match": true}'
        elif prompt == prompts.TRANSCRIBE_2D:
            text = '{"layout": "flow", "children": [{"block": "block_1"}]}'
        elif prompt.startswith(prompts.TRANSCRIBE_3D.split("{n}")[0]) and "on a turntable" in prompt:
            text = '{"parts": [{"name": "body", "shape": "cube", "material": {"color": "blue"}}], "relations": []}'
        elif prompt.startswith(prompts.DIFF_RANKED.splitlines()[0]):
            text = '[{"where":"centre","what":"The candidate is wider","prominence":"high"}]'
        elif prompt.startswith(prompts.DIFF_PAIRWISE.splitlines()[0]):
            text = '[{"tag":"main label","target_bbox":[100,200,800,900],"render_bbox":null}]'
        return {"id": "vharness-mock", "object": "chat.completion", "model": "mock", "choices": [_choice(text)]}


def create_backend(settings: Settings) -> VisionBackend:
    if settings.provider == "mock":
        return MockBackend()
    if settings.provider == "gemini":
        return GeminiRestBackend(settings)
    return OpenAICompatBackend(settings)
