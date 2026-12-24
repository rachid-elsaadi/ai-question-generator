"""Turn a list of questions into an ordered exam paper shared by every export.

The student and teacher versions are built from the same Paper, so question
numbers and option order always match between them.
"""
from __future__ import annotations

import random
from pathlib import Path
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..models import QUESTION_TYPES, Question

PART_TITLES = {
    "mcq": ("Multiple choice", "Choose the one best answer."),
    "true_false": ("True or false", "Circle True or False."),
    "short_answer": ("Short answer", "Answer in one or two sentences."),
}
STATUS_ORDER = ("accepted", "needs_review", "rejected")
_NUMBERED = re.compile(r"^\s*\(?\d+[.)]\s+")
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def is_rtl(text: str) -> bool:
    """True when most letters are Arabic script."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if _ARABIC.match(c)) / len(letters) > 0.5


@dataclass
class PaperItem:
    number: int
    question: Question
    options: list[str]                 # in printed order
    answer_letter: str = ""            # for mcq, the letter of the correct option
    show_source: bool = False          # teacher copy names the notes file (papers made from several files)

    @property
    def answer_text(self) -> str:
        if self.question.type == "mcq":
            return f"{self.answer_letter}. {self.question.answer}"
        return self.question.answer


@dataclass
class Paper:
    title: str
    subtitle: str = ""
    date: str = ""
    parts: list[tuple[str, str, list[PaperItem]]] = field(default_factory=list)  # (title, instructions, items)
    rtl: bool = False
    sources: list[str] = field(default_factory=list)  # notes files the questions came from

    @property
    def items(self) -> list[PaperItem]:
        return [item for _, _, items in self.parts for item in items]

    @property
    def total(self) -> int:
        return len(self.items)


def build_paper(
    questions: list[Question],
    *,
    title: str = "Practice questions",
    subtitle: str = "",
    statuses: tuple[str, ...] | list[str] | None = ("accepted", "needs_review"),
    types: list[str] | None = None,
    difficulties: list[str] | None = None,
    limit: int | None = None,
    group_by_type: bool = True,
    shuffle_questions: bool = False,
    shuffle_options: bool = False,
    seed: int = 0,
    **_: Any,
) -> Paper:
    """Select, order and number questions.

    ``statuses`` keeps questions whose quality status is listed (questions that
    were never checked are kept). Pass ``statuses=None`` to keep everything.
    """
    rng = random.Random(seed)
    chosen = []
    for q in questions:
        status = (q.quality or {}).get("status")
        if statuses is not None and status is not None and status not in statuses:
            continue
        if types and q.type not in types:
            continue
        if difficulties and q.difficulty not in difficulties:
            continue
        chosen.append(q)
    if shuffle_questions:
        rng.shuffle(chosen)
    if limit is not None:
        chosen = chosen[:limit]

    groups: list[tuple[str, str, list[Question]]]
    if group_by_type:
        groups = [(PART_TITLES[t][0], PART_TITLES[t][1], [q for q in chosen if q.type == t])
                  for t in QUESTION_TYPES]
        groups = [g for g in groups if g[2]]
    else:
        groups = [("Questions", "", chosen)] if chosen else []

    sources = list(dict.fromkeys(q.source_file for q in chosen if q.source_file))
    paper = Paper(title=title, subtitle=subtitle, date=date.today().isoformat(),
                  rtl=is_rtl(" ".join(q.question for q in chosen[:10])), sources=sources)
    number = 0
    for index, (part_title, instructions, group) in enumerate(groups):
        label = f"Part {chr(65 + index)}: {part_title}" if len(groups) > 1 else part_title
        items = []
        for q in group:
            number += 1
            options = list(q.options) if q.type == "mcq" else []
            if options and all(_NUMBERED.match(o) for o in options):  # "1. Privacy" from older banks
                if q.answer in options:
                    q.answer = _NUMBERED.sub("", q.answer, count=1)
                options = [_NUMBERED.sub("", o, count=1) for o in options]
            if shuffle_options and options:
                rng.shuffle(options)
            letter = chr(65 + options.index(q.answer)) if q.type == "mcq" and q.answer in options else ""
            items.append(PaperItem(number=number, question=q, options=options, answer_letter=letter,
                                   show_source=len(sources) > 1))
        paper.parts.append((label, instructions, items))
    return paper


def tag_line(q: Question, show_source: bool = False) -> str:
    parts = [q.topic, q.difficulty]
    if show_source and q.source_file:
        parts.insert(0, Path(q.source_file).stem)
    quality = q.quality or {}
    if quality.get("status"):
        parts.append(f"quality: {quality['status'].replace('_', ' ')} ({quality.get('score')})")
    return " · ".join(p for p in parts if p)


def review_notes(q: Question) -> list[str]:
    return [i["message"] for i in (q.quality or {}).get("issues", [])]
