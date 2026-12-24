"""Any server that speaks the OpenAI chat-completions API (hosted or local)."""
from __future__ import annotations

import os
from typing import Any

from .base import LLMError, LLMProvider, post_json


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(self, model: str, base_url: str, api_key_env: str = "OPENAI_API_KEY",
                 temperature: float = 0.4, timeout: float = 180, json_mode: bool = True) -> None:
        if not model:
            raise LLMError("no model set for the openai_compatible provider (config/settings.json or --model)")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = os.environ.get(api_key_env, "") if api_key_env else ""
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.timeout = timeout
        self.json_mode = json_mode

    def complete(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        data = post_json(f"{self.base_url}/chat/completions", payload, headers=headers, timeout=self.timeout)
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"unexpected response: {str(data)[:300]}") from exc
