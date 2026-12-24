"""Save and load question banks: JSON (the data) and Markdown (for a human to read)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .generator import GenerationResult
from .models import Question
from .quality import bank_summary

SCHEMA_VERSION = "0.2"


def result_to_dict(result: GenerationResult) -> dict[str, Any]:
    questions = result.questions
    return {
        "schema_version": SCHEMA_VERSION,
        "generator_version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_file": Path(result.source_file).name,
        "source_files": list(dict.fromkeys(q.source_file for q in questions if q.source_file)),
        "provider": result.provider,
        "model": result.model,
        "options": result.options,
        "summary": {
            "sections": result.sections,
            "requested": result.requested,
            "questions": len(questions),
            "rejected": len(result.rejected),
            "by_type": dict(Counter(q.type for q in questions)),
            "by_difficulty": dict(Counter(q.difficulty for q in questions)),
            "by_topic": dict(Counter(q.topic for q in questions)),
        },
        "quality": bank_summary(questions),
        "questions": [q.to_dict() for q in questions],
        "rejected": result.rejected,
        "errors": result.errors,
        "source_texts": result.source_texts,
    }


def save_json(result: GenerationResult, path: str | Path) -> Path:
    return write_json(result_to_dict(result), path)


def write_json(data: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_bank(path: str | Path) -> tuple[dict[str, Any], list[Question]]:
    """Load a saved bank. Returns (the whole JSON dict, the questions as objects)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise ValueError(f"{path} is not a question bank (no 'questions' list)")
    return data, [Question.from_dict(q) for q in data["questions"]]


def refresh_bank(data: dict[str, Any], questions: list[Question]) -> dict[str, Any]:
    """Write the (re-checked) questions back into a loaded bank dict."""
    data = dict(data)
    data["questions"] = [q.to_dict() for q in questions]
    data["quality"] = bank_summary(questions)
    data["schema_version"] = SCHEMA_VERSION
    summary = dict(data.get("summary") or {})
    summary.update(questions=len(questions),
                   by_type=dict(Counter(q.type for q in questions)),
                   by_difficulty=dict(Counter(q.difficulty for q in questions)),
                   by_topic=dict(Counter(q.topic for q in questions)))
    data["summary"] = summary
    return data


def save_markdown(result: GenerationResult | list[Question], path: str | Path, *, title: str = "") -> Path:
    questions = result.questions if isinstance(result, GenerationResult) else result
    if isinstance(result, GenerationResult):
        title = title or Path(result.source_file).name
        intro = f"{len(questions)} questions, provider `{result.provider}` (`{result.model}`)."
    else:
        intro = f"{len(questions)} questions."
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# Generated questions: {title}", "", intro, ""]
    for number, q in enumerate(questions, start=1):
        lines.append(f"## {number}. {q.question}")
        lines.append("")
        status = ""
        if q.quality:
            status = f" | quality: {q.quality.get('status')} ({q.quality.get('score')})"
        lines.append(f"*{q.type} | topic: {q.topic} | difficulty: {q.difficulty} | id: {q.id}{status}*")
        lines.append("")
        if q.type == "mcq":
            for letter, option in zip("ABCDEFGH", q.options):
                lines.append(f"- {letter}. {option}")
            lines.append("")
        lines.append(f"**Answer:** {q.answer}")
        if q.explanation:
            lines.append("")
            lines.append(f"**Why:** {q.explanation}")
        for issue in (q.quality or {}).get("issues", []):
            lines.append("")
            lines.append(f"> {issue['severity'].upper()} ({issue['check']}): {issue['message']}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
