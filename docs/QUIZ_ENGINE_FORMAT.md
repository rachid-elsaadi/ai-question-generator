# Quiz-engine export format: `qgen-quiz/1.0`

`python main.py export <bank.json> --formats quiz_json` (or the **Quiz engine · JSON**
button in the app) writes `<name>.quiz.json`. It contains only the questions chosen for
the paper (by default: accepted and needs-review), numbered in the same order as the
printed papers.

The AII108 quiz engine's own import format was not confirmed during the project. This
format is a neutral hand-over: every field the engine is likely to need is present and
named plainly. A converter to the engine's format can be added to
`qgen/export/quiz_engine.py`.

```json
{
  "format": "qgen-quiz/1.0",
  "generator": "ai-question-generator 0.1.0",
  "title": "Artificial Intelligence Applications",
  "description": "Practice questions",
  "created": "2026-12-18",
  "question_count": 3,
  "questions": [
    {
      "id": "ai-security-e-book-101-002",
      "number": 1,
      "type": "single_choice",
      "prompt": "Which collection type cannot be changed after it is created?",
      "choices": [{"id": "A", "text": "list"}, {"id": "B", "text": "tuple"},
                  {"id": "C", "text": "dictionary"}, {"id": "D", "text": "set"}],
      "correct_choice": "B",
      "points": 1,
      "topic": "Tuples",
      "difficulty": "easy",
      "explanation": "A tuple is an ordered collection that cannot be changed.",
      "source": {"file": "python_basics.md", "section": "Lists, tuples and dictionaries"},
      "quality": {"status": "accepted", "score": 100}
    }
  ]
}
```

| Field | Meaning |
| --- | --- |
| `type` | `single_choice` (MCQ), `true_false` or `short_text` |
| `choices`, `correct_choice` | MCQ only; `correct_choice` is the `id` of the right choice |
| `correct_answer` | true/false only; `true` or `false` |
| `model_answer`, `grading` | short answer only; `grading` is `manual` (a teacher marks against the model answer) |
| `difficulty` | `easy`, `medium` or `hard` |
| `quality` | status and score from the automatic checks |

The CSV export (`<name>.quiz.csv`, UTF-8 with BOM so Excel shows Arabic correctly) has one
row per question: `number, id, type, question, option_a … option_f, correct, answer_text,
explanation, topic, difficulty, quality_status`. For MCQ, `correct` is the letter.
