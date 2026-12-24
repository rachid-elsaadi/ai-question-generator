import base64
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import ui_server

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "notes" / "python_basics.md"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_server, "OUTPUT", tmp_path)
    monkeypatch.setattr(ui_server, "UPLOADS", tmp_path / "ui_uploads")
    srv = ui_server.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def post(url, payload):
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_page_generate_reopen_and_export(server, tmp_path):
    assert get(server + "/")[0] == 200
    status, _, body = post(server + "/api/generate", {
        "filename": "python_basics.md", "file": base64.b64encode(SAMPLE.read_bytes()).decode(),
        "provider": "offline", "types": "non_mcq", "difficulty": "easy_medium", "count": 4})
    bank = json.loads(body)
    assert status == 200, bank
    assert bank["questions"] and {q["type"] for q in bank["questions"]} <= {"true_false", "short_answer"}

    status, banks = get(server + "/api/banks")
    assert json.loads(banks)["banks"][0]["path"] == "app/python_basics.questions.json"
    assert get(server + "/api/bank?path=app/python_basics.questions.json")[0] == 200

    status, headers, data = post(server + "/api/export", {"bank": bank, "format": "pdf", "version": "student"})
    assert status == 200 and data.startswith(b"%PDF")
    assert "python_basics.student.pdf" in headers["Content-Disposition"]
    status, _, data = post(server + "/api/export", {"bank": bank, "format": "docx", "version": "teacher"})
    assert status == 200 and data[:2] == b"PK"


def test_errors_and_path_traversal(server):
    status, body = get(server + "/api/bank?path=../config/settings.json")
    assert status == 400 and b"Not a saved question bank" in body
    status, _, body = post(server + "/api/generate", {"filename": "x.exe", "file": "", "provider": "offline"})
    assert status == 400 and b".pdf" in body
    status, _, body = post(server + "/api/export", {"bank": {"questions": []}, "format": "pdf"})
    assert status == 400


def test_generate_from_several_files(server, tmp_path):
    second = tmp_path / "files.md"
    second.write_text("## Files\n\nA file is a named collection of data stored on a disk. A path is a string that "
                      "describes where a file is stored. A folder is a container that holds files and folders.",
                      encoding="utf-8")
    files = [{"filename": p.name, "file": base64.b64encode(p.read_bytes()).decode()} for p in (SAMPLE, second)]
    status, _, body = post(server + "/api/generate", {"files": files, "provider": "offline",
                                                       "types": "non_mcq", "difficulty": "easy_medium", "count": 4})
    bank = json.loads(body)
    assert status == 200, bank
    assert bank["source_files"] == ["python_basics.md", "files.md"]
    assert bank["saved_as"] == "app/python_basics+files.questions.json"
    status, _, body = post(server + "/api/generate", {"files": files * 2, "provider": "offline"})
    assert status == 400 and b"1 to 3" in body
