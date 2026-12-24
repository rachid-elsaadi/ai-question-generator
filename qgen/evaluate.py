"""Sprint 2 evaluation: how well do the automatic checks agree with a human reviewer?

Labels come from a reviewed bank: either the ``spot_check_findings`` list saved
in the bank JSON ([{"question_id": ..., "finding": ...}]) or a separate labels
file in the same shape. A question with a finding is "flagged by the human";
every other reviewed question counts as "passed by the human".
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .models import Question
from .quality import check_bank

_PAGE = re.compile(r"^##\s+Page\s+(\d+)\s*$", re.MULTILINE)
_LABEL_PAGE = re.compile(r"/\s*(?P<stem>[^/]+?)\s*/\s*page\s+(?P<page>\d+)", re.IGNORECASE)


def load_page_sources(extracted_dir: str | Path) -> dict[tuple[str, int], str]:
    """Read ``<stem>.md`` files with ``## Page N`` headings (as written by generate_course.py)."""
    pages: dict[tuple[str, int], str] = {}
    for path in Path(extracted_dir).glob("*.md"):
        text = path.read_text(encoding="utf-8")
        marks = list(_PAGE.finditer(text))
        for i, mark in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            pages[(path.stem, int(mark.group(1)))] = text[mark.end():end].strip()
    return pages


def resolve_sources(questions: list[Question], bank: dict[str, Any],
                    extracted_dir: str | Path | None = None) -> dict[str, str]:
    """Map each question's source_section to its text, from the bank or extracted pages."""
    sources = dict(bank.get("source_texts") or {})
    if extracted_dir:
        pages = load_page_sources(extracted_dir)
        for q in questions:
            if q.source_section in sources:
                continue
            match = _LABEL_PAGE.search(q.source_section)
            if match:
                text = pages.get((match.group("stem").strip(), int(match.group("page"))))
                if text:
                    sources[q.source_section] = text
    return sources


def load_labels(bank: dict[str, Any], labels_path: str | Path | None = None) -> dict[str, str]:
    data = json.loads(Path(labels_path).read_text(encoding="utf-8")) if labels_path else bank.get("spot_check_findings")
    if isinstance(data, dict):
        data = data.get("spot_check_findings") or data.get("findings") or []
    return {str(item["question_id"]): str(item.get("finding", "")) for item in (data or [])}


def evaluate(questions: list[Question], findings: dict[str, str], sources: dict[str, str]) -> dict[str, Any]:
    """Re-check the questions and compare the checker's verdict with the human findings."""
    check_bank(questions, sources)
    rows = []
    tp = fp = fn = tn = 0
    for q in questions:
        human_flag = q.id in findings
        machine_flag = q.quality["status"] != "accepted"
        tp += human_flag and machine_flag
        fp += machine_flag and not human_flag
        fn += human_flag and not machine_flag
        tn += not human_flag and not machine_flag
        rows.append({
            "id": q.id, "question": q.question, "human_finding": findings.get(q.id, ""),
            "checker_status": q.quality["status"], "checker_score": q.quality["score"],
            "checker_issues": [i["check"] for i in q.quality["issues"]],
            "has_source": q.source_section in sources,
        })
    caught = Counter(c for r in rows if r["human_finding"] for c in set(r["checker_issues"]))
    false_alarms = Counter(c for r in rows if not r["human_finding"] for c in set(r["checker_issues"]))
    flagged = tp + fn
    return {
        "questions": len(questions),
        "with_source_text": sum(r["has_source"] for r in rows),
        "human_flagged": flagged,
        "human_passed": fp + tn,
        "checker_flagged": tp + fp,
        "confusion": {"both_flagged": tp, "checker_only": fp, "human_only": fn, "both_passed": tn},
        "recall": round(tp / flagged, 3) if flagged else None,          # human-flagged questions the checker caught
        "precision": round(tp / (tp + fp), 3) if (tp + fp) else None,   # checker flags the human also flagged
        "agreement": round((tp + tn) / len(questions), 3) if questions else None,
        "checker_status": dict(Counter(r["checker_status"] for r in rows)),
        "checks_on_human_flagged": dict(caught.most_common()),
        "checks_on_human_passed": dict(false_alarms.most_common()),
        "rows": rows,
    }


def evaluation_markdown(report: dict[str, Any], title: str) -> str:
    c = report["confusion"]
    pct = lambda v: "n/a" if v is None else f"{100 * v:.0f}%"
    lines = [
        f"# Quality-check evaluation: {title}",
        "",
        f"{report['questions']} questions; {report['human_flagged']} flagged by the human reviewer, "
        f"{report['human_passed']} not flagged. Source text found for {report['with_source_text']}.",
        "",
        "| | Human flagged | Human did not flag |",
        "| --- | --- | --- |",
        f"| Checker flagged (needs review or rejected) | {c['both_flagged']} | {c['checker_only']} |",
        f"| Checker accepted | {c['human_only']} | {c['both_passed']} |",
        "",
        f"- Recall (human-flagged questions the checker also flagged): {pct(report['recall'])}",
        f"- Precision (checker flags the human also made): {pct(report['precision'])}",
        f"- Agreement: {pct(report['agreement'])}",
        "",
        "Questions the human did not flag were not certified correct, so 'checker only' flags are not all false alarms.",
        "",
        "Caveat: the checks were designed with the faults found in the first course bank in mind (for example "
        "'primary goal' questions and yes/no true/false items). On that bank these numbers are optimistic; "
        "confirm them on a newly reviewed bank.",
        "",
        "## Checks that fired",
        "",
        "| Check | On human-flagged | On not flagged |",
        "| --- | --- | --- |",
    ]
    names = sorted(set(report["checks_on_human_flagged"]) | set(report["checks_on_human_passed"]),
                   key=lambda n: -report["checks_on_human_flagged"].get(n, 0))
    for name in names:
        lines.append(f"| {name} | {report['checks_on_human_flagged'].get(name, 0)} | "
                     f"{report['checks_on_human_passed'].get(name, 0)} |")
    lines += ["", "## Human-flagged questions the checker accepted", ""]
    missed = [r for r in report["rows"] if r["human_finding"] and r["checker_status"] == "accepted"]
    lines += [f"- **{r['id']}**: {r['question']}  \n  Human: {r['human_finding']}" for r in missed] or ["None."]
    return "\n".join(lines) + "\n"
