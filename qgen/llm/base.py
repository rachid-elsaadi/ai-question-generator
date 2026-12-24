"""Provider interface: anything that can turn a prompt into text."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class LLMError(Exception):
    """Raised when a provider cannot return a completion."""


class LLMProvider:
    name = "base"
    model = ""

    def complete(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        """Return the model's reply. ``context`` carries the structured inputs
        (section text, count, types); real LLM providers ignore it."""
        raise NotImplementedError


def post_json(url: str, payload: dict[str, Any], *, headers: dict[str, str] | None = None,
              timeout: float = 180) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise LLMError(f"{url} returned HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"could not reach {url}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise LLMError(f"{url} returned a non-JSON response") from exc
