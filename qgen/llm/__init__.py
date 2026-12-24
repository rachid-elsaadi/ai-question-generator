"""LLM providers and the factory that builds one from settings."""
from __future__ import annotations

from typing import Any

from .base import LLMError, LLMProvider
from .offline import OfflineProvider
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatibleProvider

PROVIDERS = ("ollama", "openai_compatible", "offline")

__all__ = ["LLMError", "LLMProvider", "OfflineProvider", "OllamaProvider",
           "OpenAICompatibleProvider", "PROVIDERS", "build_provider"]


def build_provider(name: str, settings: dict[str, Any], *, model: str | None = None) -> LLMProvider:
    options = dict(settings.get(name) or {})
    if model:
        options["model"] = model
    if name == "ollama":
        return OllamaProvider(
            model=options.get("model", ""),
            host=options.get("host", "http://localhost:11434"),
            temperature=options.get("temperature", 0.4),
            timeout=options.get("timeout", 180),
        )
    if name == "openai_compatible":
        return OpenAICompatibleProvider(
            model=options.get("model", ""),
            base_url=options.get("base_url", "https://api.openai.com/v1"),
            api_key_env=options.get("api_key_env", "OPENAI_API_KEY"),
            temperature=options.get("temperature", 0.4),
            timeout=options.get("timeout", 180),
            json_mode=options.get("json_mode", True),
        )
    if name == "offline":
        return OfflineProvider(seed=options.get("seed", 0))
    raise LLMError(f"unknown provider {name!r}; choose one of {', '.join(PROVIDERS)}")
