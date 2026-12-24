"""Ollama / OpenAI-compatible providers against a local stub HTTP server."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from qgen.llm import LLMError, build_provider


@pytest.fixture
def stub():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, dict(self.headers), body))
            if self.path == "/api/chat":
                reply = {"message": {"content": '{"questions": []}'}}
            elif self.path == "/v1/chat/completions":
                reply = {"choices": [{"message": {"content": '{"questions": []}'}}]}
            else:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"nope")
                return
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()


def test_ollama_request_shape(stub):
    url, seen = stub
    provider = build_provider("ollama", {"ollama": {"host": url, "model": "llama3.1"}})
    assert provider.complete("sys", "usr") == '{"questions": []}'
    path, _, body = seen[0]
    assert path == "/api/chat"
    assert body["model"] == "llama3.1" and body["format"] == "json" and body["stream"] is False
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_openai_compatible_request_shape(stub, monkeypatch):
    url, seen = stub
    monkeypatch.setenv("TEST_KEY", "secret")
    settings = {"openai_compatible": {"base_url": url + "/v1", "model": "m", "api_key_env": "TEST_KEY"}}
    provider = build_provider("openai_compatible", settings, model="override")
    assert provider.complete("sys", "usr") == '{"questions": []}'
    _, headers, body = seen[0]
    assert headers["Authorization"] == "Bearer secret"
    assert body["model"] == "override" and body["response_format"] == {"type": "json_object"}


def test_http_and_connection_errors_become_llm_errors(stub):
    url, _ = stub
    with pytest.raises(LLMError, match="HTTP 404"):
        build_provider("openai_compatible", {"openai_compatible": {"base_url": url + "/bad", "model": "m"}}).complete("s", "u")
    with pytest.raises(LLMError, match="could not reach"):
        build_provider("ollama", {"ollama": {"host": "http://127.0.0.1:9", "model": "m", "timeout": 2}}).complete("s", "u")


def test_missing_model_and_unknown_provider():
    with pytest.raises(LLMError, match="no Ollama model"):
        build_provider("ollama", {})
    with pytest.raises(LLMError, match="unknown provider"):
        build_provider("magic", {})
