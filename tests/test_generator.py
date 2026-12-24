import json

import pytest

from qgen.generator import ParseError, generate_from_sections, parse_questions_json
from qgen.llm import LLMError, LLMProvider
from qgen.notes import Section

SA = {"type": "short_answer", "question": "What does append() do?", "answer": "Adds an item to a list."}
MCQ = {"type": "mcq", "question": "Which collection is mutable?", "options": ["list", "tuple", "str", "int"],
       "answer": "list", "topic": "Mutability", "difficulty": "hard"}


class FakeProvider(LLMProvider):
    name = "fake"
    model = "fake-1"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, system, user, *, context=None):
        self.calls.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def sections(n=1):
    return [Section(title=f"Topic {i}", text="Some notes about lists.") for i in range(1, n + 1)]


@pytest.mark.parametrize("reply", [
    json.dumps({"questions": [SA]}),
    json.dumps([SA]),
    json.dumps(SA),
    "Here you go:\n```json\n" + json.dumps({"questions": [SA]}) + "\n```\nHope this helps!",
    "Sure! " + json.dumps({"questions": [SA]}) + " Done.",
])
def test_parse_accepts_common_reply_shapes(reply):
    assert parse_questions_json(reply) == [SA]


def test_parse_rejects_non_json():
    with pytest.raises(ParseError):
        parse_questions_json("I could not think of any questions.")


def test_questions_get_ids_tags_and_source():
    provider = FakeProvider([json.dumps({"questions": [SA, MCQ]})])
    result = generate_from_sections(sections(), provider, source_file="data/Week 1.md", top_up=False)
    first, second = result.questions
    assert (first.id, second.id) == ("week-1-001", "week-1-002")
    assert (first.topic, first.difficulty) == ("Topic 1", "medium")       # defaults
    assert (second.topic, second.difficulty) == ("Mutability", "hard")    # from the model
    assert first.source_file == "Week 1.md" and first.source_section == "Topic 1"
    assert "Some notes about lists." in provider.calls[0]


def test_malformed_duplicate_and_unrequested_items_are_dropped_with_reasons():
    bad = {"type": "mcq", "question": "Which one is right?", "options": ["a", "b", "c"], "answer": "z"}
    tf = {"type": "true_false", "question": "Lists are mutable.", "answer": "True"}
    provider = FakeProvider([json.dumps({"questions": [SA, bad, dict(SA), tf]})])
    result = generate_from_sections(sections(), provider, types=["mcq", "short_answer"], top_up=False)
    assert len(result.questions) == 1
    reasons = [r["reason"] for r in result.rejected]
    assert "not one of the options" in reasons[0]
    assert reasons[1] == "duplicate question"
    assert "not requested" in reasons[2]


def test_retries_once_then_records_the_section_as_failed():
    provider = FakeProvider(["garbage", json.dumps([SA]), LLMError("down"), "still garbage"])
    result = generate_from_sections(sections(2), provider, top_up=False)
    assert len(result.questions) == 1
    assert len(provider.calls) == 4
    assert len(result.errors) == 1 and result.errors[0].startswith("Topic 2")


def test_max_questions_stops_early():
    replies = [json.dumps([SA, MCQ]), json.dumps([SA])]
    provider = FakeProvider(replies)
    result = generate_from_sections(sections(2), provider, max_questions=1)
    assert len(result.questions) == 1
    assert len(provider.calls) == 1


def test_unknown_type_request_is_an_error():
    with pytest.raises(ValueError, match="unknown question type"):
        generate_from_sections(sections(), FakeProvider([]), types=["essay"])


def test_slots_are_in_the_prompt_and_unrequested_difficulty_is_dropped():
    from qgen.options import GenerationOptions
    hard_mcq = dict(MCQ, difficulty="hard")
    easy_mcq = dict(MCQ, question="Which collection is ordered?", difficulty="easy")
    provider = FakeProvider([json.dumps([hard_mcq, easy_mcq])])
    options = GenerationOptions(types={"mcq": 1}, difficulties={"hard": 1}, total=2)
    result = generate_from_sections(sections(), provider, options=options, top_up=False)
    assert '2 x multiple choice ("mcq"), difficulty "hard"' in provider.calls[0]
    assert [q.difficulty for q in result.questions] == ["hard"]
    assert result.rejected[0]["reason"] == "difficulty easy was not requested"
    assert result.requested == 2


def test_wrong_number_of_mcq_options_is_dropped():
    from qgen.options import GenerationOptions
    provider = FakeProvider([json.dumps([MCQ])])
    options = GenerationOptions(types={"mcq": 1}, total=1, mcq_options=5)
    result = generate_from_sections(sections(), provider, options=options, top_up=False)
    assert not result.questions
    assert "5 were requested" in result.rejected[0]["reason"]


def test_top_up_round_asks_again_for_missing_questions():
    from qgen.options import GenerationOptions
    second = dict(SA, question="What does remove() do?", answer="Removes an item.")
    provider = FakeProvider([json.dumps([SA]), json.dumps([second])])
    options = GenerationOptions(types={"short_answer": 1}, total=2)
    result = generate_from_sections(sections(), provider, options=options)
    assert len(result.questions) == 2
    assert len(provider.calls) == 2


def test_quality_is_attached_and_source_text_kept():
    provider = FakeProvider([json.dumps([SA])])
    result = generate_from_sections(sections(), provider, per_section=1)
    question = result.questions[0]
    assert question.quality["status"] in ("accepted", "needs_review", "rejected")
    assert result.source_texts["Topic 1"] == "Some notes about lists."


def test_several_notes_files_share_the_questions(tmp_path):
    from qgen.generator import generate_from_files
    from qgen.llm import OfflineProvider
    from qgen.options import GenerationOptions
    texts = {
        "a.md": "# A\n\n## Terms\n\nA list is an ordered collection of items that can change. A tuple is an ordered "
                "collection that cannot change. A set is an unordered collection of unique items.",
        "b.md": "# B\n\n## Files\n\nA file is a named collection of data stored on a disk. A path is a string that "
                "describes where a file is stored. A folder is a container that holds files and other folders.",
    }
    paths = []
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
        paths.append(tmp_path / name)
    options = GenerationOptions(types={"true_false": 1, "short_answer": 1}, difficulties={"easy": 1, "medium": 1},
                                total=4)
    result = generate_from_files(paths, OfflineProvider(), options=options)
    by_file = {}
    for q in result.questions:
        by_file[q.source_file] = by_file.get(q.source_file, 0) + 1
        assert q.source_section.startswith(q.source_file + " / ")
    assert by_file == {"a.md": 2, "b.md": 2}
    assert set(result.source_texts) == {q.source_section for q in result.questions}


def test_more_than_three_notes_files_is_refused(tmp_path):
    from qgen.generator import generate_from_files
    from qgen.llm import OfflineProvider
    paths = []
    for i in range(4):
        (tmp_path / f"n{i}.md").write_text("A list is an ordered collection of items that can change.")
        paths.append(tmp_path / f"n{i}.md")
    with pytest.raises(ValueError, match="at most 3"):
        generate_from_files(paths, OfflineProvider())
    with pytest.raises(ValueError, match="different names"):
        generate_from_files([paths[0], paths[0]], OfflineProvider())
