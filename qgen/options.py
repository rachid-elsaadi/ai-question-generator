"""Generation options: which question types, which difficulties, how many.

A *blueprint* turns the options into a list of question slots, for example
``[("mcq", "easy"), ("true_false", "hard"), ...]``. Slots are handed to the
sections in turn, so a 10-question paper with a 50/30/20 difficulty mix gets
5 easy, 3 medium and 2 hard questions spread across the notes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import DIFFICULTIES, QUESTION_TYPES

# Named presets for the question-type choice.
TYPE_PRESETS = {
    "mixed": ["mcq", "true_false", "short_answer"],
    "mcq": ["mcq"],
    "non_mcq": ["true_false", "short_answer"],
    "true_false": ["true_false"],
    "short_answer": ["short_answer"],
}
TYPE_PRESET_ALIASES = {"non-mcq": "non_mcq", "nonmcq": "non_mcq", "all": "mixed", "tf": "true_false",
                       "short": "short_answer", "written": "short_answer"}

DIFFICULTY_PRESETS = {
    "mixed": {"easy": 1, "medium": 1, "hard": 1},
    "balanced": {"easy": 30, "medium": 50, "hard": 20},
    "easy": {"easy": 1},
    "medium": {"medium": 1},
    "hard": {"hard": 1},
    "easy_medium": {"easy": 1, "medium": 1},
    "medium_hard": {"medium": 1, "hard": 1},
}


class OptionsError(ValueError):
    """Raised for invalid generation options."""


@dataclass
class GenerationOptions:
    types: dict[str, float] = field(default_factory=lambda: {t: 1.0 for t in QUESTION_TYPES})
    difficulties: dict[str, float] = field(default_factory=lambda: {d: 1.0 for d in DIFFICULTIES})
    total: int | None = None          # total questions wanted; None = per_section x sections
    per_section: int = 3
    mcq_options: int = 4              # number of choices in a multiple-choice question

    def __post_init__(self) -> None:
        self.types = _clean_weights(self.types, QUESTION_TYPES, "question type")
        self.difficulties = _clean_weights(self.difficulties, DIFFICULTIES, "difficulty")
        if self.per_section < 1 or self.per_section > 10:
            raise OptionsError("questions per section must be between 1 and 10")
        if self.total is not None and not 1 <= self.total <= 500:
            raise OptionsError("total questions must be between 1 and 500")
        if not 3 <= self.mcq_options <= 6:
            raise OptionsError("multiple-choice questions need 3 to 6 options")

    @property
    def type_list(self) -> list[str]:
        return [t for t in QUESTION_TYPES if t in self.types]

    @property
    def difficulty_list(self) -> list[str]:
        return [d for d in DIFFICULTIES if d in self.difficulties]

    def describe(self) -> dict[str, Any]:
        return {
            "types": _percentages(self.types),
            "difficulties": _percentages(self.difficulties),
            "total": self.total,
            "per_section": self.per_section,
            "mcq_options": self.mcq_options,
        }

    @classmethod
    def from_settings(cls, generation: dict[str, Any] | None, **overrides: Any) -> "GenerationOptions":
        """Build options from the "generation" block of settings.json plus CLI/UI overrides.

        ``types`` and ``difficulty`` accept a preset name ("mcq", "non_mcq",
        "balanced"...), a list (["easy", "hard"]) or weights ({"easy": 30, ...}).
        """
        generation = dict(generation or {})
        generation.update({k: v for k, v in overrides.items() if v is not None})
        return cls(
            types=parse_types(generation.get("types", "mixed")),
            difficulties=parse_difficulties(generation.get("difficulty", "mixed")),
            total=generation.get("total_questions"),
            per_section=int(generation.get("questions_per_section", 3)),
            mcq_options=int(generation.get("mcq_options", 4)),
        )


def parse_types(value: Any) -> dict[str, float]:
    return _parse(value, TYPE_PRESETS, TYPE_PRESET_ALIASES, QUESTION_TYPES, "question type")


def parse_difficulties(value: Any) -> dict[str, float]:
    return _parse(value, DIFFICULTY_PRESETS, {}, DIFFICULTIES, "difficulty")


def _parse(value: Any, presets: dict, aliases: dict, allowed: tuple, what: str) -> dict[str, float]:
    if value is None or value == "":
        value = "mixed"
    if isinstance(value, dict):
        return {str(k).strip().lower(): float(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return {str(v).strip().lower(): 1.0 for v in value}
    text = str(value).strip().lower()
    text = aliases.get(text, text)
    if text in presets:
        preset = presets[text]
        return dict(preset) if isinstance(preset, dict) else {t: 1.0 for t in preset}
    weights: dict[str, float] = {}
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            name, _, number = part.partition("=")
            try:
                weights[aliases.get(name.strip(), name.strip())] = float(number)
            except ValueError as exc:
                raise OptionsError(f"bad {what} weight: {part!r}") from exc
        else:
            weights[aliases.get(part, part)] = 1.0
    if not weights:
        raise OptionsError(f"no {what} given")
    return weights


def _clean_weights(weights: dict[str, float], allowed: tuple, what: str) -> dict[str, float]:
    unknown = [k for k in weights if k not in allowed]
    if unknown:
        raise OptionsError(f"unknown {what}: {', '.join(unknown)} (choose from {', '.join(allowed)})")
    cleaned = {k: float(v) for k, v in weights.items() if float(v) > 0}
    if any(float(v) < 0 for v in weights.values()):
        raise OptionsError(f"{what} weights cannot be negative")
    if not cleaned:
        raise OptionsError(f"choose at least one {what}")
    return cleaned


def _percentages(weights: dict[str, float]) -> dict[str, int]:
    total = sum(weights.values())
    return {k: round(100 * v / total) for k, v in weights.items()}


def allocate(total: int, weights: dict[str, float]) -> dict[str, int]:
    """Split ``total`` by ``weights`` using largest remainders (counts add up exactly)."""
    weight_sum = sum(weights.values())
    raw = {k: total * v / weight_sum for k, v in weights.items()}
    counts = {k: int(r) for k, r in raw.items()}
    left = total - sum(counts.values())
    for key in sorted(raw, key=lambda k: (raw[k] - counts[k], weights[k]), reverse=True)[:left]:
        counts[key] += 1
    return counts


def plan_slots(options: GenerationOptions, total: int) -> list[tuple[str, str]]:
    """Return ``total`` (type, difficulty) slots in the requested mix, interleaved."""
    if total < 1:
        return []
    type_counts = allocate(total, options.types)
    diff_counts = allocate(total, options.difficulties)
    type_seq = _interleave(type_counts, options.type_list)
    # Give each slot the difficulty that is most behind overall and least used with
    # that type so far: totals stay exact and each type gets a spread of levels.
    remaining = dict(diff_counts)
    used: dict[tuple[str, str], int] = {}
    slots: list[tuple[str, str]] = []
    order = options.difficulty_list
    for qtype in type_seq:
        level = max((d for d in order if remaining[d] > 0),
                    key=lambda d: (remaining[d] / diff_counts[d] - used.get((qtype, d), 0), -order.index(d)))
        remaining[level] -= 1
        used[(qtype, level)] = used.get((qtype, level), 0) + 1
        slots.append((qtype, level))
    return slots


def spread(slots: list[tuple[str, str]], sections: int) -> list[list[tuple[str, str]]]:
    """Hand ``slots`` out to ``sections`` sections as evenly as possible."""
    if sections < 1:
        return []
    total = len(slots)
    if total < sections:
        # Fewer questions than sections: use sections spread evenly through the notes, not just the first ones.
        chosen = {round(i * (sections - 1) / (total - 1)) for i in range(total)} if total > 1 else ({0} if total else set())
        per_section = [1 if i in chosen else 0 for i in range(sections)]
    else:
        per_section = [total // sections + (1 if i < total % sections else 0) for i in range(sections)]
    plan: list[list[tuple[str, str]]] = []
    cursor = 0
    for count in per_section:
        plan.append(slots[cursor:cursor + count])
        cursor += count
    return plan


def build_blueprint(options: GenerationOptions, sections: int) -> list[list[tuple[str, str]]]:
    """Return, for each section, the list of (type, difficulty) slots to ask for.

    The total is spread as evenly as possible over the sections; types and
    difficulties are interleaved so each section gets a varied set.
    """
    if sections < 1:
        return []
    total = options.total if options.total is not None else options.per_section * sections
    return spread(plan_slots(options, total), sections)


def build_multi_blueprint(options: GenerationOptions, section_counts: list[int]) -> list[list[tuple[str, str]]]:
    """Like build_blueprint, for several notes files at once.

    ``section_counts`` gives the number of sections in each file, in order.
    The questions are shared equally between the files (a long file does not
    crowd out a short one), each file gets the same type and difficulty mix,
    and within a file they are spread across its sections. Returns one slot
    list per section, files one after another.
    """
    files = [n for n in section_counts if n > 0]
    if not files:
        return []
    total = options.total if options.total is not None else options.per_section * sum(files)
    slots = plan_slots(options, total)
    # Deal the interleaved slots round-robin, so every file gets the same mix.
    dealt: list[list[tuple[str, str]]] = [[] for _ in section_counts]
    active = [i for i, n in enumerate(section_counts) if n > 0]
    for index, slot in enumerate(slots):
        dealt[active[index % len(active)]].append(slot)
    plan: list[list[tuple[str, str]]] = []
    for count, file_slots in zip(section_counts, dealt):
        plan.extend(spread(file_slots, count))
    return plan


def _interleave(counts: dict[str, int], order: list[str]) -> list[str]:
    """Spread items so that equal ones are not bunched: a,b,c,a,b,a ..."""
    remaining = dict(counts)
    total = sum(remaining.values())
    taken = {k: 0 for k in remaining}
    sequence: list[str] = []
    for step in range(1, total + 1):
        # Pick the item furthest behind its fair share at this point.
        key = max((k for k in order if remaining.get(k, 0) > 0),
                  key=lambda k: (counts[k] * step / total - taken[k], -order.index(k)))
        sequence.append(key)
        taken[key] += 1
        remaining[key] -= 1
    return sequence
