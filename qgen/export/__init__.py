"""Exports: printable papers (Word, PDF) and files for the quiz engine (JSON, CSV)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..models import Question
from .paper import Paper, build_paper

FORMATS = ("docx", "pdf", "quiz_json", "csv")
VERSIONS = ("student", "teacher")

__all__ = ["FORMATS", "VERSIONS", "Paper", "build_paper", "export_all", "export_file"]


def export_file(paper: Paper, fmt: str, version: str, path: str | Path) -> Path:
    """Write one export. ``version`` matters only for docx and pdf."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "docx":
        from .docx_export import write_docx
        write_docx(paper, path, version)
    elif fmt == "pdf":
        from .pdf_export import write_pdf
        write_pdf(paper, path, version)
    elif fmt == "quiz_json":
        from .quiz_engine import write_quiz_json
        write_quiz_json(paper, path)
    elif fmt == "csv":
        from .quiz_engine import write_csv
        write_csv(paper, path)
    else:
        raise ValueError(f"unknown export format {fmt!r}; choose from {', '.join(FORMATS)}")
    return path


def export_all(questions: list[Question], out_dir: str | Path, stem: str, *,
               formats: list[str] | tuple[str, ...] = ("docx", "pdf", "quiz_json"),
               versions: list[str] | tuple[str, ...] = VERSIONS, **paper_options: Any) -> list[Path]:
    """Write every requested format; returns the files written.

    Files: ``<stem>.student.docx``, ``<stem>.teacher.pdf``, ``<stem>.quiz.json``, ``<stem>.quiz.csv``.
    """
    paper = build_paper(questions, **paper_options)
    out_dir = Path(out_dir)
    written: list[Path] = []
    for fmt in formats:
        if fmt in ("docx", "pdf"):
            for version in versions:
                written.append(export_file(paper, fmt, version, out_dir / f"{stem}.{version}.{fmt}"))
        elif fmt == "quiz_json":
            written.append(export_file(paper, fmt, "teacher", out_dir / f"{stem}.quiz.json"))
        elif fmt == "csv":
            written.append(export_file(paper, fmt, "teacher", out_dir / f"{stem}.quiz.csv"))
        else:
            raise ValueError(f"unknown export format {fmt!r}; choose from {', '.join(FORMATS)}")
    return written
