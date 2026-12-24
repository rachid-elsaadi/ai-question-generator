"""Rule-based generator that needs no model at all.

It finds definition-style sentences ("A list is an ordered collection ...")
and turns them into simple recall questions. It exists so the pipeline can be
run, demoed and tested without an LLM; the questions are basic and are not a
substitute for a real model.
"""
from __future__ import annotations

import json
import random
import re
from typing import Any

from .base import LLMProvider

_CODE_BLOCK = re.compile(r"(```|~~~).*?(\1|\Z)", re.DOTALL)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_DEFINITION = re.compile(
    r"^(?P<subject>(?:(?:An?|The)\s+)?(?P<term>[A-Za-z][\w\-]*(?:\s+[\w\-]+){0,2}?))\s+"
    r"(?P<verb>is|are|means|refers to)\s+(?P<body>(?:an?|the|any|one)\s.{12,220}?)[.]?$"
)
_NOT_TERMS = {
    "it", "this", "that", "there", "these", "those", "they", "you", "we", "he", "she",
    "here", "what", "which", "each", "one", "both", "if", "when", "why", "how",
    "in", "on", "for", "its", "their", "any", "every", "all", "some",
}


def extract_definitions(text: str) -> list[dict[str, str]]:
    """Return [{term, subject, verb, body, sentence}] for definition-like sentences."""
    text = _CODE_BLOCK.sub("\n", text)
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in text.split("\n"):
        line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)   # bullets / numbering
        line = re.sub(r"[*_`]", "", line).strip()               # markdown emphasis
        if not line or line.startswith("#") or line.startswith("|"):
            continue
        for sentence in _SENTENCE_END.split(line):
            sentence = sentence.strip()
            match = _DEFINITION.match(sentence)
            if not match:
                continue
            term = match.group("term").strip()
            first_word = term.split()[0].lower()
            if first_word in _NOT_TERMS or term.lower() in seen:
                continue
            body = match.group("body").strip()
            if term.lower() in body.lower():
                continue
            seen.add(term.lower())
            found.append({
                "term": term,
                "subject": match.group("subject").strip(),
                "verb": match.group("verb"),
                "body": body,
                "sentence": sentence if sentence.endswith(".") else sentence + ".",
            })
    return found


class OfflineProvider(LLMProvider):
    name = "offline"
    model = "rule-based"

    def __init__(self, seed: int = 0) -> None:
        self._rng = random.Random(seed)
        self._choices = 4

    def complete(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        context = context or {}
        section_text = context.get("section_text", "")
        n = int(context.get("n", 3))
        types = list(context.get("types") or ["mcq", "true_false", "short_answer"])
        topic = context.get("topic", "")
        self._choices = int(context.get("mcq_options", 4))

        definitions = extract_definitions(section_text)
        pool = [d["term"] for d in extract_definitions(context.get("doc_text") or section_text)]

        questions: list[dict[str, Any]] = []
        for index, definition in enumerate(definitions[:n]):
            others = [t for t in pool if t.lower() != definition["term"].lower()]
            qtype = types[index % len(types)]
            if qtype == "mcq" and len(others) < self._choices - 1:
                qtype = "true_false" if "true_false" in types else "short_answer"
            if qtype == "true_false" and not others and "short_answer" in types:
                qtype = "short_answer"
            questions.append(getattr(self, f"_{qtype}")(definition, others, topic))
        return json.dumps({"questions": questions}, ensure_ascii=False)

    def _mcq(self, d: dict[str, str], others: list[str], topic: str) -> dict[str, Any]:
        options = [d["term"]] + self._rng.sample(others, self._choices - 1)
        self._rng.shuffle(options)
        return {
            "type": "mcq",
            "question": f"Which term matches this description: \"{d['body']}\"?",
            "options": options,
            "answer": d["term"],
            "explanation": d["sentence"],
            "topic": topic,
            "difficulty": "easy",
        }

    def _true_false(self, d: dict[str, str], others: list[str], topic: str) -> dict[str, Any]:
        make_false = bool(others) and self._rng.random() < 0.5
        if make_false:
            wrong = self._rng.choice(others)
            statement = f"The term \"{wrong}\" {_singular(d['verb'])} {d['body']}."
        else:
            statement = d["sentence"]
        return {
            "type": "true_false",
            "question": statement,
            "answer": "False" if make_false else "True",
            "explanation": d["sentence"],
            "topic": topic,
            "difficulty": "easy",
        }

    def _short_answer(self, d: dict[str, str], others: list[str], topic: str) -> dict[str, Any]:
        return {
            "type": "short_answer",
            "question": f"Explain the term \"{d['term']}\".",
            "answer": d["sentence"],
            "explanation": "",
            "topic": topic,
            "difficulty": "medium",
        }


def _singular(verb: str) -> str:
    return "is" if verb == "are" else verb
