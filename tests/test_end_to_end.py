import json
from pathlib import Path

from qgen.cli import main
from qgen.llm.offline import extract_definitions

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "notes" / "python_basics.md"


def test_extract_definitions_finds_terms_and_skips_pronouns_and_code():
    text = "A list is an ordered collection of items.\nIt is a thing that should be skipped here.\n" \
           "```\nx is a variable in code that is ignored\n```\n- A tuple is an immutable ordered collection."
    assert [d["term"] for d in extract_definitions(text)] == ["list", "tuple"]


def test_cli_generates_valid_files_from_sample_notes(tmp_path, capsys):
    code = main(["generate", str(SAMPLE), "--provider", "offline", "--out", str(tmp_path)])
    assert code == 0

    data = json.loads((tmp_path / "python_basics.questions.json").read_text(encoding="utf-8"))
    questions = data["questions"]
    assert len(questions) >= 10
    assert data["summary"]["questions"] == len(questions)
    assert len({q["id"] for q in questions}) == len(questions)
    assert {q["type"] for q in questions} == {"mcq", "true_false", "short_answer"}
    for q in questions:
        assert q["answer"] and q["topic"] and q["difficulty"] in ("easy", "medium", "hard")
        if q["type"] == "mcq":
            assert len(q["options"]) == 4 and q["answer"] in q["options"]

    preview = (tmp_path / "python_basics.questions.md").read_text(encoding="utf-8")
    assert "**Answer:**" in preview


def test_cli_reports_missing_notes(tmp_path, capsys):
    assert main(["generate", str(tmp_path / "nope.md"), "--provider", "offline"]) == 1
    assert "not found" in capsys.readouterr().err


def test_cli_sections_command(capsys):
    assert main(["sections", str(SAMPLE)]) == 0
    assert "Functions" in capsys.readouterr().out


def test_cli_options_and_exports(tmp_path):
    code = main(["generate", str(SAMPLE), "--provider", "offline", "--out", str(tmp_path),
                 "--types", "mcq", "--difficulty", "easy", "--count", "4", "--formats", "docx,pdf,quiz_json,csv"])
    assert code == 0
    data = json.loads((tmp_path / "python_basics.questions.json").read_text(encoding="utf-8"))
    assert {q["type"] for q in data["questions"]} == {"mcq"}
    assert {q["difficulty"] for q in data["questions"]} == {"easy"}
    assert all(q["quality"]["status"] for q in data["questions"])
    for name in ("student.docx", "teacher.docx", "student.pdf", "teacher.pdf", "quiz.json", "quiz.csv"):
        assert (tmp_path / f"python_basics.{name}").is_file()


def _small_bank(tmp_path):
    bank = {
        "source_file": "unit.md",
        "source_texts": {"S": "A tuple is an ordered collection that cannot be changed after it is created."},
        "questions": [
            {"id": "u-001", "type": "mcq", "question": "Which collection cannot be changed after it is created?",
             "options": ["tuple", "list", "dict", "set"], "answer": "tuple", "topic": "Tuples",
             "difficulty": "easy", "source_section": "S"},
            {"id": "u-002", "type": "true_false", "question": "Is it true that tuples can be changed?",
             "options": ["True", "False"], "answer": "False", "topic": "Tuples", "difficulty": "hard",
             "source_section": "S"},
        ],
        "spot_check_findings": [{"question_id": "u-002", "finding": "Yes/no question."}],
    }
    path = tmp_path / "unit.questions.json"
    path.write_text(json.dumps(bank), encoding="utf-8")
    return path


def test_cli_check_evaluate_and_export(tmp_path):
    path = _small_bank(tmp_path)
    assert main(["evaluate", str(path)]) == 0
    report = json.loads((tmp_path / "unit.evaluation.json").read_text(encoding="utf-8"))
    assert report["confusion"] == {"both_flagged": 1, "checker_only": 0, "human_only": 0, "both_passed": 1}

    assert main(["check", str(path)]) == 0
    checked = json.loads(path.read_text(encoding="utf-8"))
    assert [q["quality"]["status"] for q in checked["questions"]] == ["accepted", "rejected"]
    assert checked["spot_check_findings"]  # human findings are kept

    out = tmp_path / "papers"
    assert main(["export", str(path), "--out", str(out), "--formats", "quiz_json"]) == 0
    quiz = json.loads((out / "unit.quiz.json").read_text(encoding="utf-8"))
    assert quiz["question_count"] == 1  # the rejected question is left out by default
    assert main(["export", str(path), "--out", str(out), "--formats", "quiz_json", "--include", "all"]) == 0
    assert json.loads((out / "unit.quiz.json").read_text(encoding="utf-8"))["question_count"] == 2


def test_cli_bad_options_are_reported(capsys):
    assert main(["generate", str(SAMPLE), "--provider", "offline", "--types", "essay"]) == 1
    assert "unknown question type" in capsys.readouterr().err


def test_cli_combines_up_to_three_notes_files(tmp_path):
    second = tmp_path / "files.md"
    second.write_text("## Files\n\nA file is a named collection of data stored on a disk. A path is a string that "
                      "describes where a file is stored. A folder is a container that holds files and folders.",
                      encoding="utf-8")
    out = tmp_path / "out"
    code = main(["generate", str(SAMPLE), str(second), "--provider", "offline", "--out", str(out),
                 "--types", "non_mcq", "--difficulty", "easy_medium", "--count", "4", "--formats", "docx"])
    assert code == 0
    data = json.loads((out / "python_basics+files.questions.json").read_text(encoding="utf-8"))
    assert data["source_files"] == ["python_basics.md", "files.md"]
    import zipfile
    with zipfile.ZipFile(out / "python_basics+files.teacher.docx") as z:
        teacher = z.read("word/document.xml").decode("utf-8")
    assert "files ·" in teacher  # teacher copy names the lecture each question came from
    assert main(["generate", *[str(SAMPLE)] * 4, "--provider", "offline"]) == 1
