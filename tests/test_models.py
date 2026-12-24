import pytest

from qgen.models import Question, QuestionValidationError


def make(raw, **kwargs):
    return Question.from_raw(raw, qid="t-001", default_topic="Lists", **kwargs)


def test_mcq_is_normalised():
    q = make({"type": "multiple_choice", "question": "Which type is mutable?",
              "options": ["A) tuple", "B) list", "C) string", "D) int"],
              "answer": "B", "difficulty": "EASY"})
    assert q.type == "mcq"
    assert q.options == ["tuple", "list", "string", "int"]
    assert q.answer == "list"
    assert q.difficulty == "easy"
    assert q.topic == "Lists"  # falls back to the section title


def test_mcq_answer_can_be_option_text_in_any_case():
    q = make({"type": "mcq", "question": "Which type is mutable?",
              "options": ["tuple", "list", "string"], "answer": "LIST"})
    assert q.answer == "list"


def test_option_prefix_kept_when_not_on_every_option():
    q = make({"type": "mcq", "question": "Which of these is a keyword?",
              "options": ["a. out", "def", "function", "method"], "answer": "def"})
    assert q.options[0] == "a. out"


@pytest.mark.parametrize("raw, reason", [
    ({"type": "mcq", "question": "Which type is mutable?", "options": ["a", "b"], "answer": "a"}, "at least 3"),
    ({"type": "mcq", "question": "Which type is mutable?", "options": ["a", "b", "c"], "answer": "z"}, "not one of"),
    ({"type": "mcq", "question": "Which type is mutable?", "options": ["a", "A", "c"], "answer": "c"}, "duplicate"),
    ({"type": "mcq", "question": "Which type is mutable?", "answer": "a"}, "no options"),
    ({"type": "essay", "question": "Discuss lists at length.", "answer": "x"}, "unknown question type"),
    ({"type": "short_answer", "question": "What is a list?", "answer": ""}, "answer is missing"),
    ({"type": "short_answer", "question": "Why?", "answer": "x"}, "too short"),
    ({"type": "true_false", "question": "Lists are mutable.", "answer": "maybe"}, "not True or False"),
    ("not a dict", "not a JSON object"),
])
def test_malformed_items_are_rejected(raw, reason):
    with pytest.raises(QuestionValidationError, match=reason):
        make(raw)


def test_true_false_accepts_booleans_and_sets_options():
    q = make({"type": "tf", "question": "Lists are mutable.", "answer": True})
    assert (q.answer, q.options) == ("True", ["True", "False"])


def test_unknown_difficulty_defaults_to_medium_and_source_is_kept():
    q = make({"type": "short_answer", "question": "What is a list?", "answer": "A collection.",
              "difficulty": "brutal", "topic": "Collections"},
             source_file="notes.md", source_section="Lists")
    assert q.difficulty == "medium"
    assert q.topic == "Collections"
    assert q.to_dict()["source_file"] == "notes.md"
