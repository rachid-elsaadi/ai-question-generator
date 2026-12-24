from collections import Counter

import pytest

from qgen.options import GenerationOptions, OptionsError, allocate, build_blueprint


def flat(plan):
    return [slot for section in plan for slot in section]


@pytest.mark.parametrize("value, expected", [
    ("mcq", ["mcq"]),
    ("non-mcq", ["true_false", "short_answer"]),
    ("non_mcq", ["true_false", "short_answer"]),
    ("mixed", ["mcq", "true_false", "short_answer"]),
    ("mcq,true_false", ["mcq", "true_false"]),
    (["short_answer"], ["short_answer"]),
])
def test_type_presets_and_lists(value, expected):
    assert GenerationOptions.from_settings({"types": value}).type_list == expected


def test_weights_and_difficulty_presets():
    options = GenerationOptions.from_settings({"types": "mcq=60,true_false=20,short_answer=20",
                                               "difficulty": "balanced", "total_questions": 10})
    plan = flat(build_blueprint(options, 4))
    assert Counter(t for t, _ in plan) == {"mcq": 6, "true_false": 2, "short_answer": 2}
    assert Counter(d for _, d in plan) == {"easy": 3, "medium": 5, "hard": 2}


def test_blueprint_spreads_questions_over_sections():
    options = GenerationOptions(total=7)
    plan = build_blueprint(options, 3)
    assert [len(p) for p in plan] == [3, 2, 2]
    # each type gets more than one difficulty level
    by_type = {}
    for t, d in flat(plan):
        by_type.setdefault(t, set()).add(d)
    assert all(len(levels) >= 2 for levels in by_type.values())


def test_default_total_is_per_section_times_sections():
    assert len(flat(build_blueprint(GenerationOptions(per_section=2), 5))) == 10


def test_allocate_adds_up():
    assert sum(allocate(11, {"a": 1, "b": 1, "c": 1}).values()) == 11


@pytest.mark.parametrize("settings, message", [
    ({"types": "essay"}, "unknown question type"),
    ({"difficulty": "impossible"}, "unknown difficulty"),
    ({"types": "mcq=0"}, "at least one"),
    ({"mcq_options": 9}, "3 to 6"),
    ({"total_questions": 0}, "between 1 and 500"),
    ({"difficulty": "easy=abc"}, "bad difficulty weight"),
])
def test_bad_options_are_rejected(settings, message):
    with pytest.raises(OptionsError, match=message):
        GenerationOptions.from_settings(settings)


def test_few_questions_use_sections_spread_through_the_notes():
    plan = build_blueprint(GenerationOptions(total=3), 9)
    assert [i for i, p in enumerate(plan) if p] == [0, 4, 8]


def test_multi_file_blueprint_shares_questions_equally():
    from qgen.options import build_multi_blueprint
    options = GenerationOptions(total=9, types={"mcq": 2, "true_false": 1})
    plan = build_multi_blueprint(options, [6, 1, 2])
    assert len(plan) == 9
    per_file = [sum(len(p) for p in plan[:6]), len(plan[6]), sum(len(p) for p in plan[7:])]
    assert per_file == [3, 3, 3]
    assert Counter(t for t, _ in flat(plan)) == {"mcq": 6, "true_false": 3}
