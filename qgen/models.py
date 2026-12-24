"""Question data model and the structural normalisation applied to raw LLM output.

Sprint 1 only guarantees that a question is *well-formed* (right fields, the
answer is one of the options, etc.). Judging whether a question is *good* is
Sprint 2 (quality checks and evaluation).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, fields
from typing import Any

QUESTION_TYPES = ("mcq", "true_false", "short_answer")
DIFFICULTIES = ("easy", "medium", "hard")

_TYPE_ALIASES = {
    "mcq": "mcq",
    "multiple_choice": "mcq",
    "multiple-choice": "mcq",
    "multiple choice": "mcq",
    "multiplechoice": "mcq",
    "true_false": "true_false",
    "true-false": "true_false",
    "true/false": "true_false",
    "true or false": "true_false",
    "truefalse": "true_false",
    "tf": "true_false",
    "boolean": "true_false",
    "short_answer": "short_answer",
    "short-answer": "short_answer",
    "short answer": "short_answer",
    "short": "short_answer",
    "open": "short_answer",
}

_OPTION_PREFIX = re.compile(r"^\s*[\(\[]?([A-Ha-h]|[1-8])[\)\].:]\s+")
_LETTER_ONLY = re.compile(r"^\s*[\(\[]?([A-Ha-h]|[1-8])[\)\].:]?\s*$")
_TRUE_WORDS = {"true", "t", "yes", "correct", "صح", "صحيح"}
_FALSE_WORDS = {"false", "f", "no", "incorrect", "خطأ", "خطا"}


class QuestionValidationError(ValueError):
    """Raised when a raw question cannot be turned into a well-formed Question."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value).strip()


@dataclass
class Question:
    id: str
    type: str
    question: str
    answer: str
    topic: str
    difficulty: str
    options: list[str] = field(default_factory=list)
    explanation: str = ""
    source_file: str = ""
    source_section: str = ""
    quality: dict[str, Any] = field(default_factory=dict)  # filled by qgen.quality (Sprint 2)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Question":
        """Load a saved question, ignoring keys this version does not know."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    @classmethod
    def from_raw(
        cls,
        raw: Any,
        *,
        qid: str,
        default_topic: str = "",
        source_file: str = "",
        source_section: str = "",
    ) -> "Question":
        """Build a Question from one raw item produced by a provider.

        Tolerates the usual LLM variations (type aliases, "B" as the answer,
        "A) ..." prefixes on options) and raises QuestionValidationError for
        anything that cannot be repaired safely.
        """
        if not isinstance(raw, dict):
            raise QuestionValidationError("item is not a JSON object")

        qtype = _TYPE_ALIASES.get(_text(raw.get("type")).lower())
        if qtype is None:
            raise QuestionValidationError(f"unknown question type: {raw.get('type')!r}")

        question = _text(raw.get("question"))
        if len(question) < 8:
            raise QuestionValidationError("question text is missing or too short")

        answer = _text(raw.get("answer"))
        if not answer:
            raise QuestionValidationError("answer is missing")

        options: list[str] = []
        if qtype == "mcq":
            options, answer = _normalise_mcq(raw.get("options"), answer)
        elif qtype == "true_false":
            lowered = answer.lower().rstrip(".")
            if lowered in _TRUE_WORDS:
                answer = "True"
            elif lowered in _FALSE_WORDS:
                answer = "False"
            else:
                raise QuestionValidationError(f"true/false answer is not True or False: {answer!r}")
            options = ["True", "False"]

        difficulty = _text(raw.get("difficulty")).lower()
        if difficulty not in DIFFICULTIES:
            difficulty = "medium"

        return cls(
            id=qid,
            type=qtype,
            question=question,
            answer=answer,
            topic=_text(raw.get("topic")) or default_topic or "General",
            difficulty=difficulty,
            options=options,
            explanation=_text(raw.get("explanation")),
            source_file=source_file,
            source_section=source_section,
        )


def _normalise_mcq(raw_options: Any, answer: str) -> tuple[list[str], str]:
    if isinstance(raw_options, dict):  # {"A": "...", "B": "..."}
        raw_options = [raw_options[k] for k in sorted(raw_options)]
    if not isinstance(raw_options, list):
        raise QuestionValidationError("mcq has no options list")

    options = [_text(o) for o in raw_options if _text(o)]
    # Strip "A) " style prefixes only when every option has one.
    if options and all(_OPTION_PREFIX.match(o) for o in options):
        options = [_OPTION_PREFIX.sub("", o, count=1).strip() for o in options]

    if len(options) < 3:
        raise QuestionValidationError("mcq needs at least 3 options")
    if len(options) > 6:
        raise QuestionValidationError("mcq has more than 6 options")
    if len({o.lower() for o in options}) != len(options):
        raise QuestionValidationError("mcq has duplicate options")

    def find(candidate: str) -> str | None:
        for option in options:
            if option.lower() == candidate.lower():
                return option
        return None

    match = find(answer)
    if match is None:
        letter = _LETTER_ONLY.match(answer)
        if letter:
            mark = letter.group(1).upper()
            index = int(mark) - 1 if mark.isdigit() else ord(mark) - ord("A")
            if index < len(options):
                match = options[index]
    if match is None and _OPTION_PREFIX.match(answer):
        match = find(_OPTION_PREFIX.sub("", answer, count=1).strip())
    if match is None:
        raise QuestionValidationError(f"mcq answer {answer!r} is not one of the options")
    return options, match
