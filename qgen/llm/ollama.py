"""Local models through Ollama (https://ollama.com)."""
from __future__ import annotations

from typing import Any

from .base import LLMError, LLMProvider, post_json


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: str, host: str = "http://localhost:11434",
                 temperature: float = 0.4, timeout: float = 180) -> None:
        if not model:
            raise LLMError("no Ollama model set (config/settings.json or --model)")
        self.model = model
        self.host = host.rstrip("/")
        self.temperature = temperature
        self.timeout = timeout

    def complete(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        data = post_json(
            f"{self.host}/api/chat",
            {
                "model": self.model,
                "stream": False,
                "format": "json",
                "options": {"temperature": self.temperature},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=self.timeout,
        )
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise LLMError(f"unexpected Ollama response: {str(data)[:300]}") from exc
