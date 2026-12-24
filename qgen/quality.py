"""Sprint 2: automatic quality checks for generated questions.

Every question gets a ``quality`` block:

    {"score": 0-100, "status": "accepted" | "needs_review" | "rejected",
     "issues": [{"check": "...", "severity": "error" | "warning", "message": "..."}]}

The checks are rules, not understanding: they catch common, visible faults
(a true/false written as a question, an answer that never appears in the
notes, a number that contradicts the explanation...). Passing them does not
prove a question is correct; a teacher still reviews the bank. An optional
model review (``review_provider``) adds a second opinion from an LLM.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from .models import DIFFICULTIES, Question

ERROR_PENALTY = 40
WARNING_PENALTY = 15
# Checks that matter more than a typical warning. "Primary/main X" questions were the most
# common fault a human reviewer found in the first course bank (see docs/SPRINT_2_EVALUATION.md).
PENALTIES = {"ambiguous_superlative": 20}
ACCEPT_SCORE = 85  # warnings only and score at or above this -> accepted

STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be been being this that these
those it its into than then there their they them which who whom whose what when where why how can could
should would will may might must do does did done not no nor so such also only other some any each all most
more many much very about over under between both own same just has have had having our your his her
we you he she i me my us one two three use used using via per within without upon""".split())

_REFERS_TO_SOURCE = re.compile(
    r"\b(the|this|these) (notes?|text|article|lecture|passage|reading|document|section|chapter|paper|e-?book|slides?)\b"
    r"|\bdiscussed (here|above|in)\b|\bmentioned (above|in the)\b|\baccording to the (author|text|notes)\b",
    re.IGNORECASE)
_YES_NO_START = re.compile(r"^\s*(is|are|was|were|does|do|did|can|could|will|would|should|has|have|had)\b|\bis it true\b",
                           re.IGNORECASE)
_SUPERLATIVE = re.compile(
    r"\b(primary|main|key|most important|biggest|greatest|best|major|principal|overall|ultimate)\s+"
    r"(\w+\s+)?(goal|purpose|reason|benefit|focus|aim|advantage|objective|role|factor|impact|function|concern|"
    r"challenge|risk|use|driver|value|outcome|criticism|limitation|idea)s?\b",
    re.IGNORECASE)
_VAGUE = re.compile(r"\bmain (focus|topic|idea|point|theme)\b|\bwhat is (this|the) (article|text|section) about\b",
                    re.IGNORECASE)
_ALL_NONE = re.compile(r"\b(all|none|both|neither) of the (above|options|answers)\b", re.IGNORECASE)
_NEGATIVE = re.compile(r"\b(NOT|EXCEPT)\b|\bwhich (of the following )?is not\b|\bis not a\b", re.IGNORECASE)
_HIGHER_ORDER = re.compile(r"\b(why|how does|how do|how would|compare|contrast|difference|differ|relationship|"
                           r"trade-?off|evaluate|justify|explain|analy[sz]e|predict|what would happen|cause|effect|"
                           r"impact of .* on|best explains|most likely)\b", re.IGNORECASE)
_RECALL = re.compile(r"^\s*(what is|what are|which|who|when|where|define|name|list)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def content_words(text: str) -> list[str]:
    words = re.findall(r"\w+", text.lower())
    return [_stem(w) for w in words if len(w) > 2 and w not in STOPWORDS and not w.isdigit()]


def _stem(word: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def coverage(text: str, source_words: set[str]) -> float:
    """Share of ``text``'s content words that appear in the source."""
    words = content_words(text)
    if not words:
        return 1.0
    return sum(1 for w in words if w in source_words) / len(words)


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def jaccard(a: str, b: str) -> float:
    x, y = set(content_words(a)), set(content_words(b))
    if not x or not y:
        return 0.0
    return len(x & y) / len(x | y)


def _issue(check: str, severity: str, message: str) -> dict[str, str]:
    return {"check": check, "severity": severity, "message": message}


def check_question(q: Question, source_text: str | None = None) -> list[dict[str, str]]:
    """Run the single-question checks. ``source_text`` enables the grounding checks."""
    issues: list[dict[str, str]] = []
    text = q.question

    if _REFERS_TO_SOURCE.search(text):
        issues.append(_issue("refers_to_source", "error",
                             "Mentions the notes/article; students will not have them. Make it self-contained."))
    if q.type == "true_false" and (text.rstrip().endswith("?") or _YES_NO_START.search(text)):
        issues.append(_issue("tf_not_statement", "error",
                             "True/false item is written as a question; rewrite it as a statement."))
    if q.type in ("mcq", "true_false") and _SUPERLATIVE.search(text):
        issues.append(_issue("ambiguous_superlative", "warning",
                             "Asks for the primary/main/key item; check that the notes name exactly one."))
    if _VAGUE.search(text) or len(content_words(text)) < 2:
        issues.append(_issue("vague_question", "warning", "Question is vague; ask about a specific fact or idea."))
    if q.type == "mcq":
        if any(_ALL_NONE.search(o) for o in q.options):
            issues.append(_issue("all_none_of_above", "error", "Avoid 'all/none of the above' options."))
        if _NEGATIVE.search(text):
            issues.append(_issue("negative_stem", "warning",
                                 "Negative question (NOT/EXCEPT); check every other option is supported by the notes."))
        others = [o for o in q.options if o != q.answer]
        if others:
            mean_other = sum(len(o) for o in others) / len(others)
            if mean_other and len(q.answer) > 1.8 * mean_other and len(q.answer) - mean_other > 25:
                issues.append(_issue("answer_length_giveaway", "warning",
                                     "Correct option is much longer than the others, which gives it away."))
        for i, a in enumerate(q.options):
            for b in q.options[i + 1:]:
                if jaccard(a, b) >= 0.8:
                    issues.append(_issue("similar_options", "warning", f"Options are nearly the same: {a!r} / {b!r}."))
                    break
    if q.type != "true_false" and len(content_words(q.answer)) >= 2:
        answer_words = set(content_words(q.answer))
        if answer_words <= set(content_words(text)):
            issues.append(_issue("circular", "error", "The answer only repeats words from the question."))
    if q.explanation and numbers(q.answer) and numbers(q.explanation) and not (numbers(q.answer) & numbers(q.explanation)):
        issues.append(_issue("explanation_mismatch", "error",
                             "The numbers in the answer and the explanation do not match."))
    if q.type == "short_answer" and len(q.answer) > 400:
        issues.append(_issue("long_answer", "warning", "Model answer is long; trim it to what a student must say."))

    # Difficulty label sanity check.
    higher = bool(_HIGHER_ORDER.search(text))
    if q.difficulty == "hard" and not higher and (_RECALL.search(text) or q.type == "true_false"):
        issues.append(_issue("difficulty_overstated", "warning", "Labelled hard but reads as simple recall."))
    if q.difficulty == "easy" and higher and q.type != "true_false":
        issues.append(_issue("difficulty_understated", "warning", "Labelled easy but asks the student to explain or compare."))

    if source_text:
        issues.extend(_grounding(q, source_text))
    return issues


def _grounding(q: Question, source_text: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    source_words = set(content_words(source_text))
    source_numbers = numbers(source_text)
    claim = q.question if q.type == "true_false" else re.sub(r"^\s*\(?\d+[.)]\s+", "", q.answer)

    missing_numbers = numbers(claim) - source_numbers
    if missing_numbers and not (q.type == "true_false" and q.answer == "False"):
        issues.append(_issue("number_not_in_notes", "error",
                             f"Number(s) {', '.join(sorted(missing_numbers))} in the answer do not appear in the notes."))

    if q.type == "true_false" and q.answer == "False":
        return issues  # a false statement is not expected to match the notes
    score = coverage(claim, source_words)
    if score < 0.25:
        issues.append(_issue("not_in_notes", "error", "The answer is not found in the notes it was written from."))
    elif score < 0.5:
        issues.append(_issue("weakly_supported", "warning", "Only part of the answer appears in the notes; verify it."))

    if q.type == "mcq":
        answer_cov = coverage(q.answer, source_words)
        rivals = [o for o in q.options if o != q.answer and coverage(o, source_words) >= max(0.8, answer_cov)
                  and len(content_words(o)) >= 2]
        if rivals:
            issues.append(_issue("other_option_in_notes", "warning",
                                 f"{len(rivals)} other option(s) also appear in the notes; check only one is correct."))
    return issues


def check_duplicates(questions: list[Question], threshold: float = 0.7) -> dict[str, list[dict[str, str]]]:
    """Flag a question that is nearly the same as an earlier one."""
    found: dict[str, list[dict[str, str]]] = {}
    for i, q in enumerate(questions):
        for earlier in questions[:i]:
            if jaccard(q.question, earlier.question) >= threshold:
                found.setdefault(q.id, []).append(_issue(
                    "near_duplicate", "warning", f"Very similar to question {earlier.id}."))
                break
    return found


def summarise(issues: list[dict[str, str]]) -> dict[str, Any]:
    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = len(issues) - errors
    score = 100 - ERROR_PENALTY * errors
    score -= sum(PENALTIES.get(i["check"], WARNING_PENALTY) for i in issues if i["severity"] == "warning")
    score = max(0, score)
    if errors:
        status = "rejected"
    elif score >= ACCEPT_SCORE:
        status = "accepted"
    else:
        status = "needs_review"
    return {"score": score, "status": status, "issues": issues}


def check_bank(questions: list[Question], source_texts: dict[str, str] | None = None, *,
               review_provider: Any = None) -> dict[str, Any]:
    """Check every question in place (sets ``q.quality``) and return a summary."""
    source_texts = source_texts or {}
    duplicates = check_duplicates(questions)
    for q in questions:
        source = source_texts.get(q.source_section)
        issues = check_question(q, source) + duplicates.get(q.id, [])
        if review_provider is not None and source:
            issues.extend(model_review(q, source, review_provider))
        q.quality = summarise(issues)
        if review_provider is not None:
            q.quality["model_reviewed"] = bool(source)
    return bank_summary(questions)


def bank_summary(questions: Iterable[Question]) -> dict[str, Any]:
    questions = list(questions)
    statuses = {"accepted": 0, "needs_review": 0, "rejected": 0}
    checks: dict[str, int] = {}
    for q in questions:
        quality = q.quality or {}
        statuses[quality.get("status", "needs_review")] = statuses.get(quality.get("status", "needs_review"), 0) + 1
        for issue in quality.get("issues", []):
            checks[issue["check"]] = checks.get(issue["check"], 0) + 1
    scores = [q.quality.get("score", 0) for q in questions if q.quality]
    return {
        "checked": len(scores),
        "average_score": round(sum(scores) / len(scores), 1) if scores else None,
        "by_status": statuses,
        "issues_by_check": dict(sorted(checks.items(), key=lambda kv: -kv[1])),
    }


# --- optional second opinion from a model -------------------------------------------------

def model_review(q: Question, source_text: str, provider: Any) -> list[dict[str, str]]:
    """Ask a model whether the question is supported, correct and unambiguous."""
    from .generator import ParseError  # local import avoids a cycle
    from .llm import LLMError
    from .prompts import REVIEW_SYSTEM_PROMPT, build_review_prompt
    import json

    lines = [f"Type: {q.type}", f"Question: {q.question}"]
    if q.type == "mcq":
        lines += [f"Option {chr(65 + i)}: {o}" for i, o in enumerate(q.options)]
    lines += [f"Given answer: {q.answer}", f"Stated difficulty: {q.difficulty}"]
    prompt = build_review_prompt(question_text="\n".join(lines), notes=source_text)
    try:
        reply = provider.complete(REVIEW_SYSTEM_PROMPT, prompt, context={"review": True, "question": q.to_dict(),
                                                                         "section_text": source_text})
        start, end = reply.find("{"), reply.rfind("}")
        verdict = json.loads(reply[start:end + 1]) if 0 <= start < end else None
    except (LLMError, ParseError, ValueError):
        verdict = None
    if not isinstance(verdict, dict):
        return [_issue("model_review_failed", "warning", "The model review did not return a usable verdict.")]

    issues: list[dict[str, str]] = []
    extra = "; ".join(str(i) for i in verdict.get("issues") or [] if i)[:200]
    suffix = f" ({extra})" if extra else ""
    if verdict.get("supported") is False or verdict.get("correct") is False:
        issues.append(_issue("model_says_incorrect", "error", "Model review: answer not supported or incorrect" + suffix))
    if verdict.get("single_answer") is False:
        issues.append(_issue("model_says_ambiguous", "error", "Model review: more than one answer could be correct" + suffix))
    if verdict.get("clear") is False:
        issues.append(_issue("model_says_unclear", "warning", "Model review: question is unclear" + suffix))
    level = str(verdict.get("difficulty", "")).lower()
    if level in DIFFICULTIES and level != q.difficulty:
        issues.append(_issue("model_difficulty", "warning", f"Model review rates this {level}, not {q.difficulty}."))
    return issues
