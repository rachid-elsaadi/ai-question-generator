# AI Question Generator for Exam-Prep: sprint plan

Programme: AI Learning Platform. This project is the AI engine of the exam-prep
platform; its questions load into Init_PySquad's quiz engine (AII108).

## Sprint 1: first questions generated from lecture notes (DONE)

| Item | Where |
| --- | --- |
| Read lecture notes (.md, .txt, .pdf, .docx) | `qgen/notes.py` |
| Split notes into sections that fit one prompt | `qgen/notes.py` |
| Prompt a model for questions with answers | `qgen/prompts.py`, `qgen/generator.py` |
| Three question types: mcq, true_false, short_answer | `qgen/models.py` |
| Topic and difficulty tag on every question (assigned by the model, section title as fallback) | `qgen/models.py` |
| Drop malformed items (answer not in options, missing fields, duplicates) and record why | `qgen/generator.py` |
| Providers: Ollama, OpenAI-compatible API, offline rule-based | `qgen/llm/` |
| Save JSON data and a readable Markdown preview | `qgen/storage.py` |
| Command line and tests | `main.py`, `tests/` |

Real-model follow-up (26 November 2026): the supplied ARTIFICIAL INTELLIGENCE
APPLICATIONS PDFs are now used with local Ollama (`qwen2.5:1.5b`). The course
starter bank samples sections rather than covering every page. Factual errors,
ambiguous distractors, and inaccurate difficulty labels remain review concerns.
Automated provider tests still use a stub server; the hosted provider has not been
verified against a real service.

## Sprint 2: quality checks and evaluation (DONE, 18 December 2026)

| Item | Where |
| --- | --- |
| 18 automatic checks per question (wording, grounding in the notes, distractors, numbers, difficulty label, near-duplicates) | `qgen/quality.py` |
| Score 0-100 and a status per question: accepted / needs review / rejected | `qgen/quality.py` |
| Optional second opinion from the model (`--model-review`) | `qgen/quality.py`, `qgen/prompts.py` |
| Evaluation against the human spot-check of the course bank: recall 69%, precision 84% | `qgen/evaluate.py`, `docs/SPRINT_2_EVALUATION.md` |
| Choice of question types (mixed, MCQ only, non-MCQ, custom mix) and difficulty (presets or weights), total count, choices per MCQ | `qgen/options.py` |

## Sprint 3: working demo with the quiz engine; final presentation (DONE, 18 December 2026)

| Item | Where |
| --- | --- |
| Quiz-engine export in a documented format (`qgen-quiz/1.0`) and CSV | `qgen/export/quiz_engine.py`, `docs/QUIZ_ENGINE_FORMAT.md` |
| Printable papers: student copy (no answers) and teacher copy (answers, explanations, quality notes, answer key), Word and PDF | `qgen/export/` |
| Web app: generate with options, quality view, student/teacher views, take-the-quiz demo, downloads | `ui_server.py`, `ui/index.html` |
| Final presentation | Slides artifact (link in the project) |
| Up to 3 lecture notes files in one run, combined into one paper (added 20 December 2026) | `qgen/generator.py` (`generate_from_files`), `qgen/options.py`, `ui_server.py` |

Still open: the export uses our own format because the AII108 import format was never
confirmed. Writing a converter for it is one function in `qgen/export/quiz_engine.py`.

## Open questions

1. What import format does the AII108 quiz engine expect (file type, field names, how the
   correct answer is marked, which question types it supports)? Until this is known the
   export uses `qgen-quiz/1.0` (see `docs/QUIZ_ENGINE_FORMAT.md`).
2. Which model will the team use for the demo (local Ollama model or a hosted API)?
3. What language and format are the real lecture notes in?
