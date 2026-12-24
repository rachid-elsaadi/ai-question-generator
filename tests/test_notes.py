import pytest

from qgen.notes import NotesError, load_notes, split_into_sections

BODY = "This paragraph is long enough to count as real lecture content for the splitter to keep. " * 2


def test_splits_on_headings_and_drops_thin_sections():
    text = f"# Course\n\nshort intro\n\n## Lists\n\n{BODY}\n\n### Tuples\n\n{BODY}\n\n## Empty\n\n"
    sections = split_into_sections(text)
    assert [s.title for s in sections] == ["Lists", "Tuples"]


def test_hash_inside_code_fence_is_not_a_heading():
    text = f"## Loops\n\n{BODY}\n\n```python\n# this is a comment\nx = 1\n```\n\n{BODY}"
    sections = split_into_sections(text)
    assert len(sections) == 1
    assert "# this is a comment" in sections[0].text


def test_notes_without_headings_use_fallback_title():
    sections = split_into_sections(BODY, fallback_title="Week 3")
    assert [(s.title, s.part) for s in sections] == [("Week 3", 1)]


def test_long_section_is_split_into_parts_under_the_limit():
    text = "## Big\n\n" + "\n\n".join(BODY for _ in range(10))
    sections = split_into_sections(text, max_chars=500)
    assert len(sections) > 1
    assert all(len(s.text) <= 500 for s in sections)
    assert sections[1].label == "Big (part 2)"
    assert {s.title for s in sections} == {"Big"}


def test_single_huge_paragraph_is_hard_split():
    sections = split_into_sections("x" * 2500, max_chars=1000)
    assert [len(s.text) for s in sections] == [1000, 1000, 500]


def test_load_notes_reads_text_and_reports_problems(tmp_path):
    good = tmp_path / "n.txt"
    good.write_text("﻿Hello\r\nworld", encoding="utf-8", newline="")
    assert load_notes(good) == "Hello\nworld"

    with pytest.raises(NotesError, match="not found"):
        load_notes(tmp_path / "missing.md")
    empty = tmp_path / "e.md"
    empty.write_text("   \n")
    with pytest.raises(NotesError, match="empty"):
        load_notes(empty)
    odd = tmp_path / "n.pptx"
    odd.write_text("x")
    with pytest.raises(NotesError, match="unsupported"):
        load_notes(odd)
