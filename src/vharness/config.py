"""Environment-backed settings shared by CLI, server, and backends."""

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

Provider = Literal["openai", "gemini", "mock"]
DEFAULTS = {
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash"),
    "mock": ("", "mock"),
}


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    provider: Provider = "openai"
    api_key: SecretStr | None = None
    base_url: str = ""
    model: str = ""
    workspace_root: Path = Field(default_factory=Path.cwd, validate_default=True)
    timeout_seconds: float = Field(default=120.0, gt=0, allow_inf_nan=False)
    max_retries: int = Field(default=2, ge=0)
    max_tokens: int = Field(default=4096, gt=0)

    @model_validator(mode="before")
    @classmethod
    def provider_defaults(cls, values):
        if not isinstance(values, dict):
            return values
        provider = values.get("provider", "openai")
        if not isinstance(provider, str) or provider not in DEFAULTS:
            raise ValueError("provider must be openai, gemini, or mock")
        base_url, model = DEFAULTS[provider]
        return dict(values, base_url=values.get("base_url") or base_url,
                    model=values.get("model") or model)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        if not value:
            return value
        try:
            url = urlsplit(value)
            port = url.port
        except ValueError:
            raise ValueError("base URL has an invalid hostname or port") from None
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or url.query or url.fragment or port == 0 or any(char.isspace() for char in value)):
            raise ValueError("base URL must be an HTTP(S) URL without credentials, query, or fragment")
        return value.rstrip("/")

    @field_validator("workspace_root")
    @classmethod
    def validate_workspace(cls, value: Path) -> Path:
        try:
            root = value.expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("workspace root must be an existing directory") from exc
        if not root.is_dir():
            raise ValueError("workspace root must be an existing directory")
        return root

    @classmethod
    def from_env(cls, workspace_root: str | Path | None = None) -> "Settings":
        env = os.environ
        provider = (env.get("VHARNESS_PROVIDER") or "openai").strip().lower()
        fallback_key = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}.get(provider)
        values = {
            "provider": provider,
            "api_key": env.get("VHARNESS_API_KEY") or (env.get(fallback_key) if fallback_key else None),
            "base_url": env.get("VHARNESS_BASE_URL") or (env.get("OPENAI_BASE_URL") if provider == "openai" else None),
            "model": env.get("VHARNESS_MODEL"),
            "workspace_root": workspace_root if workspace_root is not None else env.get("VHARNESS_WORKSPACE_ROOT"),
            "timeout_seconds": env.get("VHARNESS_TIMEOUT_SECONDS"),
            "max_retries": env.get("VHARNESS_MAX_RETRIES"),
            "max_tokens": env.get("VHARNESS_MAX_TOKENS"),
        }
        return cls.model_validate({key: value for key, value in values.items() if value is not None and value != ""})
