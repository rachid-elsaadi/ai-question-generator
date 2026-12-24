"""Files for the quiz engine (Init_PySquad, AII108).

The engine's import format was not confirmed during the project, so this
writes a documented, neutral format (``qgen-quiz/1.0``, see
docs/QUIZ_ENGINE_FORMAT.md) plus a CSV that most quiz tools and spreadsheets
can import. When the engine's own format is known, add a writer here.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .. import __version__
from .paper import Paper

FORMAT_NAME = "qgen-quiz/1.0"
MAX_OPTIONS = 6


def quiz_dict(paper: Paper) -> dict[str, Any]:
    questions = []
    for item in paper.items:
        q = item.question
        entry: dict[str, Any] = {
            "id": q.id,
            "number": item.number,
            "type": {"mcq": "single_choice", "true_false": "true_false", "short_answer": "short_text"}[q.type],
            "prompt": q.question,
            "points": 1,
            "topic": q.topic,
            "difficulty": q.difficulty,
            "explanation": q.explanation,
        }
        if q.type == "mcq":
            entry["choices"] = [{"id": chr(65 + i), "text": o} for i, o in enumerate(item.options)]
            entry["correct_choice"] = item.answer_letter
        elif q.type == "true_false":
            entry["correct_answer"] = q.answer == "True"
        else:
            entry["model_answer"] = q.answer
            entry["grading"] = "manual"  # short answers are marked by the teacher against the model answer
        entry["source"] = {"file": q.source_file, "section": q.source_section}
        if q.quality:
            entry["quality"] = {"status": q.quality.get("status"), "score": q.quality.get("score")}
        questions.append(entry)
    return {
        "format": FORMAT_NAME,
        "generator": f"ai-question-generator {__version__}",
        "title": paper.title,
        "description": paper.subtitle,
        "created": paper.date,
        "question_count": len(questions),
        "questions": questions,
    }


def write_quiz_json(paper: Paper, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(quiz_dict(paper), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


CSV_COLUMNS = (["number", "id", "type", "question"] + [f"option_{chr(97 + i)}" for i in range(MAX_OPTIONS)]
               + ["correct", "answer_text", "explanation", "topic", "difficulty", "quality_status"])


def write_csv(paper: Paper, path: str | Path) -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:  # BOM so Excel reads UTF-8 / Arabic
        writer = csv.writer(handle)
        writer.writerow(CSV_COLUMNS)
        for item in paper.items:
            q = item.question
            options = item.options + [""] * (MAX_OPTIONS - len(item.options))
            correct = item.answer_letter if q.type == "mcq" else q.answer
            writer.writerow([item.number, q.id, q.type, q.question, *options[:MAX_OPTIONS], correct, q.answer,
                             q.explanation, q.topic, q.difficulty, (q.quality or {}).get("status", "")])
    return path
