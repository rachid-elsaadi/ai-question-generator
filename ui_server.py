"""Local web app: python ui_server.py, then open http://127.0.0.1:8765

Generate questions from 1-3 uploaded notes files with your choice of question types and
difficulty, see the quality checks, download student and teacher papers
(Word/PDF) and quiz-engine files, and try the questions as a quiz.
"""
from __future__ import annotations

import base64
import json
import re
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from qgen.export import FORMATS, VERSIONS, build_paper, export_file
from qgen.generator import MAX_NOTES_FILES, generate_from_files
from qgen.llm import build_provider
from qgen.models import Question
from qgen.options import GenerationOptions
from qgen.quality import check_bank
from qgen.storage import refresh_bank, result_to_dict, write_json

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
UPLOADS = OUTPUT / "ui_uploads"
MAX_UPLOAD = 12_000_000
MAX_TOTAL = 24_000_000
PROVIDERS = {"ollama", "offline", "openai_compatible"}
MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "quiz_json": "application/json",
    "csv": "text/csv",
}
EXTENSION = {"docx": "docx", "pdf": "pdf", "quiz_json": "quiz.json", "csv": "quiz.csv"}


def settings() -> dict:
    path = ROOT / "config" / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def saved_banks() -> list[dict]:
    """Question banks already in output/, newest first (for the 'open saved bank' list)."""
    banks = []
    for path in OUTPUT.rglob("*.questions.json"):
        if "ui_uploads" in path.parts:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        banks.append({"path": path.relative_to(OUTPUT).as_posix(), "modified": stat.st_mtime})
    return sorted(banks, key=lambda b: -b["modified"])[:50]


def safe_name(name: str) -> str:
    name = Path(str(name)).name
    return re.sub(r"[^\w.\- ]+", "_", name).strip() or "notes"


def generate(req: dict) -> dict:
    """Generate from 1-3 uploaded notes files (``files``: [{filename, file}]; old single-file form still works)."""
    uploads = req.get("files") or [{"filename": req.get("filename", ""), "file": req.get("file", "")}]
    config = settings()
    generation = config.get("generation") or {}
    max_files = int(generation.get("max_notes_files", MAX_NOTES_FILES))
    if not 1 <= len(uploads) <= max_files:
        raise ValueError(f"Choose 1 to {max_files} notes files.")
    names = [safe_name(u.get("filename", "")) for u in uploads]
    if len({n.lower() for n in names}) != len(names):
        raise ValueError("The notes files must have different names.")
    blobs = []
    for name, upload in zip(names, uploads):
        if Path(name).suffix.lower() not in {".md", ".txt", ".pdf", ".docx"}:
            raise ValueError(f"{name}: choose a .md, .txt, .pdf or .docx file.")
        raw = base64.b64decode(upload.get("file", ""), validate=True)
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError(f"{name} is empty or larger than 12 MB.")
        blobs.append(raw)
    if sum(len(b) for b in blobs) > MAX_TOTAL:
        raise ValueError("The files together are larger than 24 MB.")

    provider_name = req.get("provider", "ollama")
    if provider_name not in PROVIDERS:
        raise ValueError("Unknown generator.")
    model = str(req.get("model", "")).strip() or None
    provider = build_provider(provider_name, config, model=model if provider_name != "offline" else None)
    options = GenerationOptions.from_settings(
        generation, types=req.get("types"), difficulty=req.get("difficulty"),
        total_questions=int(req.get("count", 10)), mcq_options=int(req.get("mcq_options", 4)))
    if options.total and options.total > 60:
        raise ValueError("Choose at most 60 questions at a time in the app.")
    review = provider if req.get("model_review") and provider_name != "offline" else None

    UPLOADS.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, raw in zip(names, blobs):
        path = UPLOADS / name
        path.write_bytes(raw)
        paths.append(path)
    result = generate_from_files(paths, provider, max_files=max_files, options=options, review_provider=review,
                                 max_section_chars=generation.get("max_section_chars", 3000))
    if not result.questions:
        hint = " Offline mode only writes easy and medium questions." if provider_name == "offline" else \
               " Check that Ollama is running and the model is pulled."
        raise ValueError("No questions were generated." + hint)
    data = result_to_dict(result)
    stem = re.sub(r"[^\w.+\-]+", "_", "+".join(p.stem for p in paths)).strip("._")[:80] or "questions"
    saved = OUTPUT / "app" / f"{stem}.questions.json"
    write_json(data, saved)
    data["saved_as"] = saved.relative_to(OUTPUT).as_posix()
    return data


def load_saved(relative: str) -> dict:
    path = (OUTPUT / relative).resolve()
    if OUTPUT.resolve() not in path.parents or not path.name.endswith(".questions.json") or not path.is_file():
        raise ValueError("Not a saved question bank.")
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = [Question.from_dict(q) for q in data.get("questions", [])]
    if not any(q.quality for q in questions):  # older banks: check them now (file is not changed)
        sources = dict(data.get("source_texts") or {})
        extracted = path.parent / "extracted"
        if extracted.is_dir():
            from qgen.evaluate import resolve_sources
            sources = resolve_sources(questions, data, extracted)
        check_bank(questions, sources)
        data = refresh_bank(data, questions)
    data["saved_as"] = relative
    return data


def export(req: dict) -> tuple[bytes, str, str]:
    fmt, version = req.get("format"), req.get("version", "student")
    if fmt not in FORMATS or version not in VERSIONS:
        raise ValueError("Unknown export format.")
    bank = req.get("bank") or {}
    questions = [Question.from_dict(q) for q in bank.get("questions", [])]
    if not questions:
        raise ValueError("There are no questions to export.")
    include = req.get("include") or ["accepted", "needs_review"]
    paper = build_paper(
        questions,
        title=str(req.get("title") or "Practice questions")[:120],
        subtitle=str(req.get("subtitle") or "")[:160],
        statuses=None if "all" in include else tuple(include),
        types=req.get("types") or None,
        difficulties=req.get("difficulties") or None,
        shuffle_questions=bool(req.get("shuffle")),
        shuffle_options=bool(req.get("shuffle")),
        seed=int(req.get("seed", 0)),
    )
    if not paper.items:
        raise ValueError("No questions match the export filters.")
    stem = re.sub(r"[^\w\-]+", "_", Path(str(bank.get("source_file") or "questions")).stem)[:60] or "questions"
    filename = f"{stem}.{version}.{EXTENSION[fmt]}" if fmt in ("docx", "pdf") else f"{stem}.{EXTENSION[fmt]}"
    with tempfile.TemporaryDirectory() as tmp:
        out = export_file(paper, fmt, version, Path(tmp) / filename)
        return out.read_bytes(), filename, MIME[fmt]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quieter console
        pass

    def reply(self, status: int, data: bytes, kind: str, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(filename)}")
        self.end_headers()
        self.wfile.write(data)

    def json_reply(self, status: int, payload) -> None:
        self.reply(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path == "/":
                self.reply(200, (ROOT / "ui" / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/banks":
                self.json_reply(200, {"banks": saved_banks()})
            elif url.path == "/api/bank":
                self.json_reply(200, load_saved(parse_qs(url.query).get("path", [""])[0]))
            elif url.path == "/api/config":
                config = settings()
                self.json_reply(200, {"model": (config.get("ollama") or {}).get("model", ""),
                                      "generation": config.get("generation") or {}})
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001 - report every failure to the page
            self.json_reply(400, {"error": str(exc)})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4 * MAX_TOTAL // 3 + 200_000:
                raise ValueError("Request too large (24 MB of notes at most).")
            req = json.loads(self.rfile.read(size))
            if self.path == "/api/generate":
                self.json_reply(200, generate(req))
            elif self.path == "/api/export":
                data, filename, kind = export(req)
                self.reply(200, data, kind, filename)
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001
            self.json_reply(400, {"error": str(exc)})


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    print("Open http://127.0.0.1:8765 in your browser. Press Ctrl+C to stop.", flush=True)
    try:
        make_server().serve_forever()
    except KeyboardInterrupt:
        pass
