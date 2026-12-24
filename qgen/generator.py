"""The generation pipeline: notes -> sections -> prompts -> validated, checked questions."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .llm import LLMError, LLMProvider
from .models import QUESTION_TYPES, Question, QuestionValidationError
from .notes import Section, load_notes, split_into_sections
from .options import GenerationOptions, build_blueprint, build_multi_blueprint
from .prompts import SYSTEM_PROMPT, build_user_prompt


class ParseError(ValueError):
    """Raised when a provider reply contains no usable JSON."""


@dataclass
class GenerationResult:
    source_file: str
    provider: str
    model: str
    sections: int = 0
    questions: list[Question] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)  # malformed items, with the reason
    errors: list[str] = field(default_factory=list)               # sections that produced nothing
    source_texts: dict[str, str] = field(default_factory=dict)    # section label -> text, for quality checks
    options: dict[str, Any] = field(default_factory=dict)         # the options used (GenerationOptions.describe())
    requested: int = 0                                            # questions asked for


def parse_questions_json(reply: str) -> list[Any]:
    """Pull the list of raw questions out of a provider reply.

    Accepts {"questions": [...]}, a bare list, or either wrapped in code
    fences or surrounded by stray prose.
    """
    text = reply.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidates = [text]
    if fenced:
        candidates.insert(0, fenced.group(1).strip())
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if 0 <= start < end:
            candidates.append(text[start:end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            if isinstance(data.get("questions"), list):
                return data["questions"]
            if "question" in data:  # a single question object
                return [data]
    raise ParseError("reply did not contain a JSON list of questions")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:24] or "notes"


def _question_key(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def generate_from_sections(
    sections: list[Section],
    provider: LLMProvider,
    *,
    source_file: str = "",
    doc_text: str = "",
    options: GenerationOptions | None = None,
    per_section: int | None = None,
    types: list[str] | None = None,
    max_questions: int | None = None,
    retries: int = 1,
    top_up: bool = True,
    plan: list[list[tuple[str, str]]] | None = None,
    check_quality: bool = True,
    review_provider: LLMProvider | None = None,
    on_progress: Callable[[int, int, Section], None] | None = None,
) -> GenerationResult:
    """Generate questions for ``sections``.

    ``options`` controls types, difficulties and counts. The older
    ``per_section`` / ``types`` / ``max_questions`` arguments still work and
    override the matching option.
    """
    if types is not None:
        unknown = [t for t in types if t not in QUESTION_TYPES]
        if unknown:
            raise ValueError(f"unknown question type(s): {', '.join(unknown)}")
    if per_section is not None and per_section < 1:
        raise ValueError("per_section must be at least 1")
    options = options or GenerationOptions()
    if types is not None:
        options.types = {t: 1.0 for t in types}
    if per_section is not None:
        options.per_section = per_section
    if max_questions is not None and (options.total is None or options.total > max_questions):
        options.total = max_questions
    options.__post_init__()  # re-validate after overrides

    allowed_types = set(options.type_list)
    allowed_levels = set(options.difficulty_list)
    if plan is None:
        plan = build_blueprint(options, len(sections))
    elif len(plan) != len(sections):
        raise ValueError("the plan needs one slot list per section")
    total = sum(len(p) for p in plan)

    result = GenerationResult(source_file=source_file, provider=provider.name, model=provider.model,
                              sections=len(sections), options=options.describe(), requested=total)
    prefix = _slug(Path(source_file).stem if source_file else "notes")
    seen: set[str] = set()
    open_slots: list[tuple[str, str]] = [slot for section_plan in plan for slot in section_plan]

    def ask(section: Section, slots: list[tuple[str, str]]) -> int:
        """Ask for ``slots`` from one section; return how many questions were accepted."""
        user_prompt = build_user_prompt(title=section.title, notes=section.text, slots=slots,
                                        mcq_options=options.mcq_options)
        context = {"section_text": section.text, "doc_text": doc_text, "n": len(slots), "slots": slots,
                   "types": [t for t, _ in slots], "topic": section.title, "mcq_options": options.mcq_options}
        raw_items: list[Any] | None = None
        last_error = ""
        for _attempt in range(retries + 1):
            try:
                raw_items = parse_questions_json(provider.complete(SYSTEM_PROMPT, user_prompt, context=context))
                break
            except (ParseError, LLMError) as exc:
                last_error = str(exc)
        if raw_items is None:
            result.errors.append(f"{section.label}: {last_error}")
            return 0
        if not raw_items:
            result.errors.append(f"{section.label}: no questions returned")
            return 0

        accepted = 0
        for raw in raw_items[: len(slots) + 2]:  # ignore runaway replies
            if len(result.questions) >= total:
                break
            try:
                question = Question.from_raw(
                    raw,
                    qid=f"{prefix}-{len(result.questions) + 1:03d}",
                    default_topic=section.title,
                    source_file=section.source or (Path(source_file).name if source_file else ""),
                    source_section=section.label,
                )
            except QuestionValidationError as exc:
                result.rejected.append({"section": section.label, "reason": str(exc), "raw": raw})
                continue
            reason = None
            if question.type not in allowed_types:
                reason = f"type {question.type} was not requested"
            elif question.difficulty not in allowed_levels:
                reason = f"difficulty {question.difficulty} was not requested"
            elif question.type == "mcq" and len(question.options) != options.mcq_options:
                reason = f"mcq has {len(question.options)} options, {options.mcq_options} were requested"
            elif _question_key(question.question) in seen:
                reason = "duplicate question"
            if reason:
                result.rejected.append({"section": section.label, "reason": reason, "raw": raw})
                continue
            seen.add(_question_key(question.question))
            _take_slot(open_slots, question.type, question.difficulty)
            result.source_texts[section.label] = section.text
            result.questions.append(question)
            accepted += 1
        return accepted

    productive: list[Section] = []
    for index, (section, slots) in enumerate(zip(sections, plan), start=1):
        if not slots or len(result.questions) >= total:
            continue
        if on_progress:
            on_progress(index, len(sections), section)
        if ask(section, slots):
            productive.append(section)

    # One top-up round: re-ask sections that worked for the slots still open.
    if top_up and open_slots and productive and len(result.questions) < total:
        missing = list(open_slots)
        share: dict[int, list[tuple[str, str]]] = {}
        for i, slot in enumerate(missing):
            share.setdefault(i % len(productive), []).append(slot)
        for i, slots in share.items():
            if len(result.questions) >= total:
                break
            if on_progress:
                on_progress(i + 1, len(share), productive[i])
            ask(productive[i], slots)

    if check_quality:
        from .quality import check_bank  # local import: quality imports this module's types
        check_bank(result.questions, result.source_texts, review_provider=review_provider)
    return result


def _take_slot(open_slots: list[tuple[str, str]], qtype: str, level: str) -> None:
    for wanted in ((qtype, level),):
        if wanted in open_slots:
            open_slots.remove(wanted)
            return
    for slot in open_slots:
        if slot[0] == qtype:
            open_slots.remove(slot)
            return
    if open_slots:
        open_slots.pop()


def generate_from_file(
    notes_path: str | Path,
    provider: LLMProvider,
    *,
    max_section_chars: int = 3000,
    **kwargs: Any,
) -> GenerationResult:
    notes_path = Path(notes_path)
    text = load_notes(notes_path)
    fallback_title = notes_path.stem.replace("_", " ").replace("-", " ").strip().title()
    sections = split_into_sections(text, fallback_title=fallback_title, max_chars=max_section_chars)
    return generate_from_sections(sections, provider, source_file=str(notes_path), doc_text=text, **kwargs)


MAX_NOTES_FILES = 3


def generate_from_files(
    notes_paths: list[str | Path],
    provider: LLMProvider,
    *,
    name: str = "",
    max_section_chars: int = 3000,
    max_files: int = MAX_NOTES_FILES,
    options: GenerationOptions | None = None,
    **kwargs: Any,
) -> GenerationResult:
    """Generate one combined question bank from up to ``max_files`` notes files.

    The questions are shared equally between the files, with the same type and
    difficulty mix in each. Every question keeps the file it came from in
    ``source_file``. With a single file this is the same as generate_from_file.
    """
    paths = [Path(p) for p in notes_paths]
    if not paths:
        raise ValueError("give at least one notes file")
    if len(paths) > max_files:
        raise ValueError(f"at most {max_files} notes files can be used in one run (got {len(paths)})")
    if len({p.name.lower() for p in paths}) != len(paths):
        raise ValueError("the notes files must have different names")
    if len(paths) == 1:
        return generate_from_file(paths[0], provider, max_section_chars=max_section_chars, options=options, **kwargs)

    sections: list[Section] = []
    counts: list[int] = []
    texts: list[str] = []
    for path in paths:
        text = load_notes(path)
        fallback_title = path.stem.replace("_", " ").replace("-", " ").strip().title()
        file_sections = split_into_sections(text, fallback_title=fallback_title, max_chars=max_section_chars)
        if not file_sections:
            raise ValueError(f"no usable text in {path.name}")
        for section in file_sections:
            section.source = path.name
        sections.extend(file_sections)
        counts.append(len(file_sections))
        texts.append(text)

    options = options or GenerationOptions()
    if kwargs.get("per_section") is not None:
        options.per_section = kwargs["per_section"]
    if kwargs.get("max_questions") is not None and (options.total is None or options.total > kwargs["max_questions"]):
        options.total = kwargs["max_questions"]
    plan = build_multi_blueprint(options, counts)
    label = name or " + ".join(p.stem for p in paths)
    return generate_from_sections(sections, provider, source_file=label, doc_text="\n\n".join(texts),
                                  options=options, plan=plan, **kwargs)
