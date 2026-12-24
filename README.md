# AI Question Generator for Exam-Prep

Generates exam-prep questions, with answers, from lecture notes; checks their quality;
and exports printable student and teacher papers (Word and PDF) and files for the quiz
engine. Part of the AI Learning Platform programme; the questions are meant to load
into Init_PySquad's quiz engine (AII108).

**Status: all three sprints are built** (18 December 2026). See `docs/SPRINT_PLAN.md`.

| Sprint | Goal | What it added |
| --- | --- | --- |
| 1 | First questions from lecture notes | Notes reader, generator, topic and difficulty tags |
| 2 | Quality checks and evaluation | 18 automatic checks, score and status per question, evaluation against a human review |
| 3 | Demo with the quiz engine | Quiz-engine export, Word/PDF papers, web app with a quiz mode |

## Setup (Windows PowerShell)

```powershell
cd C:\Projects\ai-question-generator
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

For AI-written questions install [Ollama](https://ollama.com) and pull a model:
`ollama pull qwen2.5:1.5b` (the default). A bigger model such as `qwen2.5:7b` writes
noticeably better questions if your computer can run it; pass it with `--model`.

## The web app (easiest)

```powershell
.\.venv\Scripts\python.exe ui_server.py
```

Open http://127.0.0.1:8765. Then:

1. Upload 1 to 3 lecture notes files (PDF, Word, Markdown or text), or open a saved question bank.
   With several files you get one combined paper, with the questions shared equally between them.
2. Choose the **question types** (mixed, MCQ only, non-MCQ, true/false only, short answer
   only, or a custom mix), the **difficulty** (balanced, equal mix, easy/medium/hard only,
   or two levels), the **number of questions** and the **choices per MCQ**.
3. Read the questions in **Teacher view** (answers, explanations and quality notes) or
   **Student view** (no answers), or try them in **Take the quiz**.
4. Download the **student paper** (no answers) or **teacher paper** (answers, explanations,
   answer key) as PDF or Word, or the quiz-engine JSON or CSV.

## Command line

```powershell
# Generate: questions + quality checks + student/teacher papers + quiz file
python main.py generate notes.pdf --types mcq --difficulty balanced --count 20
python main.py generate notes.pdf --types non_mcq --difficulty easy,medium --count 10
python main.py generate notes.pdf --types mcq=60,true_false=20,short_answer=20 --difficulty easy=30,medium=50,hard=20
python main.py generate notes.md --provider offline          # no AI model needed (basic questions)
python main.py generate week1.pdf week2.pdf week3.pdf --count 30 --name midterm   # up to 3 files, one paper

# Work with a saved bank
python main.py check   output\notes\notes.questions.json      # re-run the quality checks
python main.py export  output\notes\notes.questions.json --formats docx,pdf --include accepted --shuffle
python main.py evaluate output\artificial_intelligence_applications\course.questions.json `
    --sources-dir output\artificial_intelligence_applications\extracted
python main.py sections notes.pdf                             # how the notes are split
```

| Option | Values |
| --- | --- |
| `--types` | `mixed`, `mcq`, `non_mcq`, `true_false`, `short_answer`, a list (`mcq,true_false`) or weights (`mcq=60,true_false=40`) |
| `--difficulty` | `balanced` (30/50/20), `mixed` (equal), `easy`, `medium`, `hard`, `easy_medium`, `medium_hard`, a list or weights |
| `--count` | total number of questions (spread across the notes; shared equally between files) |
| `--name` | name for the output folder and files when combining files (default: the file names joined with `+`) |
| `--mcq-options` | choices per multiple-choice question, 3 to 6 (default 4) |
| `--model-review` | also ask the model to check each question (slower) |
| `--formats` | `docx`, `pdf`, `quiz_json`, `csv` (default: docx, pdf, quiz_json) |
| `--versions` | `student`, `teacher` (default: both) |
| `--include` | quality statuses on the papers: `accepted`, `needs_review`, `rejected` or `all` (default: accepted, needs_review) |
| `--shuffle`, `--seed` | shuffle questions and choices; the student and teacher copies always match |
| `--title`, `--subtitle` | printed at the top of the papers |

Defaults for all of these live in `config/settings.json` (`generation` and `export`).

A run on `notes.pdf` writes to `output\notes\`:

| File | What it is |
| --- | --- |
| `notes.questions.json` | All questions with answers, tags and quality results (the data) |
| `notes.questions.md` | The same, easy to read |
| `notes.student.pdf` / `.docx` | Student paper: questions only, name/score line, answer lines |
| `notes.teacher.pdf` / `.docx` | Teacher paper: correct answers marked, explanations, quality notes, answer key |
| `notes.quiz.json` / `.quiz.csv` | For the quiz engine (`docs/QUIZ_ENGINE_FORMAT.md`) |

## Quality checks (Sprint 2)

Every question gets a score (0-100) and a status:

- **accepted**: no problems found (at most one minor warning)
- **needs review**: warnings, e.g. "asks for the primary goal" or "other options also appear in the notes"
- **rejected**: an error, e.g. a true/false item written as a question, an answer that is not
  in the notes, numbers that contradict the explanation, or a reference to "the article"

Rejected questions are left off the papers by default; the teacher copy lists what to check
on the rest. The checks are rules, not understanding: on the course bank they agreed with a
human reviewer on 71% of questions and caught 69% of the questions the reviewer flagged
(`docs/SPRINT_2_EVALUATION.md`). **Always read the teacher copy before giving a paper to
students.**

## Course: ARTIFICIAL INTELLIGENCE APPLICATIONS

The four PDFs are in `data\notes\artificial_intelligence_applications\`; settings in
`config\course.json` (now also `generation` and `export` blocks). `.\run-course.ps1` (or
`python generate_course.py`) regenerates the course bank and writes papers to
`output\artificial_intelligence_applications\papers\`. Regenerating replaces the saved bank
and its manual spot-check notes, so back it up first.

Ready-made papers from the saved bank (27 accepted questions) are already in
`output\artificial_intelligence_applications\papers\`.

## How it works

1. `qgen/notes.py` reads the notes and splits them on headings; long sections by paragraph.
2. `qgen/options.py` turns the type/difficulty/count choices into a plan of question slots
   spread across the sections.
3. `qgen/generator.py` asks the model for each section's slots (`qgen/prompts.py`), drops
   malformed or off-plan questions, and asks once more for any that are missing.
4. `qgen/quality.py` checks every question; `qgen/evaluate.py` compares the checks with a human review.
5. `qgen/export/` builds the papers (Word, PDF) and the quiz-engine files.
6. `ui_server.py` + `ui/index.html` are the web app.

## Arabic notes

The prompt asks the model to write in the language of the notes. Word papers set
right-to-left paragraphs for Arabic text. PDF papers need `arabic-reshaper` and
`python-bidi` (in requirements.txt) and a font with Arabic letters (Arial on Windows is
used automatically). Arabic generation has not been tested with a real lecture yet.

## Tests

```powershell
python -m pytest -q
```

88 tests, all offline. Model providers are tested against a local stub server.
