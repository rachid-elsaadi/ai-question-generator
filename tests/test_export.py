import csv
import json
import zipfile

import pytest

from qgen.export import build_paper, export_all
from qgen.export.paper import is_rtl
from qgen.models import Question


def bank():
    return [
        Question(id="q1", type="short_answer", question="What does append() do?", answer="Adds an item to a list.",
                 topic="Lists", difficulty="easy", explanation="append adds at the end.",
                 quality={"status": "accepted", "score": 100, "issues": []}),
        Question(id="q2", type="mcq", question="Which collection is immutable?", options=["list", "tuple", "dict", "set"],
                 answer="tuple", topic="Tuples", difficulty="medium",
                 quality={"status": "needs_review", "score": 70,
                          "issues": [{"check": "x", "severity": "warning", "message": "Check this one."}]}),
        Question(id="q3", type="true_false", question="Lists are immutable.", options=["True", "False"],
                 answer="False", topic="Lists", difficulty="easy",
                 quality={"status": "rejected", "score": 40, "issues": []}),
    ]


def test_paper_groups_by_type_and_skips_rejected():
    paper = build_paper(bank())
    assert [p[0] for p in paper.parts] == ["Part A: Multiple choice", "Part B: Short answer"]
    assert [i.number for i in paper.items] == [1, 2]
    assert paper.items[0].answer_letter == "B"


def test_paper_filters_and_shuffles_reproducibly():
    everything = build_paper(bank(), statuses=None)
    assert everything.total == 3
    assert build_paper(bank(), statuses=None, types=["true_false"]).total == 1
    assert build_paper(bank(), statuses=None, difficulties=["easy"]).total == 2
    a = build_paper(bank(), shuffle_options=True, seed=4).items[0]
    b = build_paper(bank(), shuffle_options=True, seed=4).items[0]
    assert a.options == b.options and a.options[ord(a.answer_letter) - 65] == "tuple"


def _docx_text(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8")


def test_student_copy_has_no_answers_teacher_copy_does(tmp_path):
    files = export_all(bank(), tmp_path, "unit", formats=["docx", "pdf", "quiz_json", "csv"], title="Unit test")
    names = sorted(f.name for f in files)
    assert names == ["unit.quiz.csv", "unit.quiz.json", "unit.student.docx", "unit.student.pdf",
                     "unit.teacher.docx", "unit.teacher.pdf"]
    student, teacher = _docx_text(tmp_path / "unit.student.docx"), _docx_text(tmp_path / "unit.teacher.docx")
    assert "Which collection is immutable?" in student and "Which collection is immutable?" in teacher
    for secret in ("Adds an item to a list.", "correct", "Answer key", "append adds at the end."):
        assert secret not in student
        assert secret in teacher
    assert "Check this one." in teacher
    for name in ("unit.student.pdf", "unit.teacher.pdf"):
        assert (tmp_path / name).read_bytes().startswith(b"%PDF")


def test_pdf_student_copy_has_no_answers(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    export_all(bank(), tmp_path, "unit", formats=["pdf"])
    student = "".join(p.extract_text() for p in pypdf.PdfReader(tmp_path / "unit.student.pdf").pages)
    teacher = "".join(p.extract_text() for p in pypdf.PdfReader(tmp_path / "unit.teacher.pdf").pages)
    assert "Adds an item to a list." not in student and "Adds an item to a list." in teacher
    assert "Answer key" in teacher


def test_quiz_engine_files(tmp_path):
    export_all(bank(), tmp_path, "unit", formats=["quiz_json", "csv"], statuses=None)
    data = json.loads((tmp_path / "unit.quiz.json").read_text(encoding="utf-8"))
    assert data["format"] == "qgen-quiz/1.0" and data["question_count"] == 3
    mcq = data["questions"][0]
    assert mcq["type"] == "single_choice" and mcq["correct_choice"] == "B"
    assert data["questions"][1]["correct_answer"] is False
    assert data["questions"][2]["grading"] == "manual"
    rows = list(csv.DictReader((tmp_path / "unit.quiz.csv").open(encoding="utf-8-sig")))
    assert rows[0]["option_b"] == "tuple" and rows[0]["correct"] == "B"


def test_rtl_detection():
    assert is_rtl("ما هو الذكاء الاصطناعي؟")
    assert not is_rtl("What is AI?")


def test_unknown_format(tmp_path):
    with pytest.raises(ValueError, match="unknown export format"):
        export_all(bank(), tmp_path, "unit", formats=["pptx"])
