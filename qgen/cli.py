"""Command line.

    python main.py generate <notes> [<notes> <notes>]   questions from 1-3 notes files + checks + exports
    python main.py check <bank.json>           re-run the quality checks on a saved bank
    python main.py evaluate <bank.json>        compare the checks with a human reviewer's findings
    python main.py export <bank.json>          student/teacher papers and quiz-engine files
    python main.py sections <notes>            show how notes are split (no model needed)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .export import FORMATS, VERSIONS, export_all
from .generator import MAX_NOTES_FILES, generate_from_files
from .llm import PROVIDERS, LLMError, build_provider
from .notes import NotesError, load_notes, split_into_sections
from .options import GenerationOptions, OptionsError
from .quality import check_bank

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS = PROJECT_ROOT / "config" / "settings.json"


def load_settings(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _csv(value: str | None) -> list[str] | None:
    return [v.strip() for v in value.split(",") if v.strip()] if value else None


def _add_paper_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--title", help="title printed on the papers")
    parser.add_argument("--subtitle", help="second line on the papers, e.g. course and week")
    parser.add_argument("--formats", help="comma-separated: " + ",".join(FORMATS))
    parser.add_argument("--versions", help="comma-separated: student,teacher (Word/PDF only)")
    parser.add_argument("--include", help="quality statuses to put on the papers: accepted,needs_review,rejected or all")
    parser.add_argument("--shuffle", action="store_true", help="shuffle question order and MCQ options")
    parser.add_argument("--seed", type=int, default=0, help="shuffle seed (same seed = same paper)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qgen", description="Generate exam-prep questions from lecture notes.")
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS, help="path to settings.json")
    commands = parser.add_subparsers(dest="command", required=True)

    gen = commands.add_parser("generate", help="generate questions from 1 to 3 notes files")
    gen.add_argument("notes", type=Path, nargs="+",
                     help=f"lecture notes (.md, .txt, .pdf, .docx); up to {MAX_NOTES_FILES} files make one combined paper")
    gen.add_argument("--name", help="name for the output folder and files (default: from the notes file names)")
    gen.add_argument("--provider", choices=PROVIDERS, help="overrides settings.json")
    gen.add_argument("--model", help="model name; overrides settings.json")
    gen.add_argument("--types", help="mixed | mcq | non_mcq | true_false | short_answer, a list "
                                     "(mcq,true_false) or weights (mcq=60,true_false=20,short_answer=20)")
    gen.add_argument("--difficulty", help="mixed | balanced | easy | medium | hard | easy_medium | medium_hard, "
                                          "a list (easy,hard) or weights (easy=30,medium=50,hard=20)")
    gen.add_argument("--count", type=int, help="total number of questions")
    gen.add_argument("--per-section", type=int, help="questions per section when --count is not given")
    gen.add_argument("--mcq-options", type=int, help="choices per multiple-choice question (3-6)")
    gen.add_argument("--model-review", action="store_true", help="also ask the model to check each question (slower)")
    gen.add_argument("--no-export", action="store_true", help="skip the Word/PDF/quiz files")
    gen.add_argument("--out", type=Path, help="output folder")
    _add_paper_args(gen)

    chk = commands.add_parser("check", help="re-run quality checks on a saved bank (updates the file)")
    chk.add_argument("bank", type=Path)
    chk.add_argument("--sources-dir", type=Path, help="folder of extracted page text (course banks)")
    chk.add_argument("--model-review", action="store_true", help="also ask the model to check each question")
    chk.add_argument("--provider", choices=PROVIDERS)
    chk.add_argument("--model")

    ev = commands.add_parser("evaluate", help="compare the quality checks with human review findings")
    ev.add_argument("bank", type=Path)
    ev.add_argument("--labels", type=Path, help="findings file; default: spot_check_findings in the bank")
    ev.add_argument("--sources-dir", type=Path, help="folder of extracted page text (course banks)")
    ev.add_argument("--out", type=Path, help="report path without extension (default: next to the bank)")

    exp = commands.add_parser("export", help="write student/teacher papers and quiz-engine files")
    exp.add_argument("bank", type=Path)
    exp.add_argument("--types", help="only these question types, e.g. mcq or true_false,short_answer")
    exp.add_argument("--difficulty", help="only these difficulties, e.g. easy,medium")
    exp.add_argument("--limit", type=int, help="at most this many questions")
    exp.add_argument("--out", type=Path, help="output folder (default: next to the bank)")
    exp.add_argument("--check", action="store_true", help="run the quality checks first (the bank file is not changed)")
    exp.add_argument("--sources-dir", type=Path, help="with --check: folder of extracted page text (course banks)")
    _add_paper_args(exp)

    sec = commands.add_parser("sections", help="show how a notes file is split (no model needed)")
    sec.add_argument("notes", type=Path)
    return parser


def _paper_options(args: argparse.Namespace, settings: dict[str, Any], default_title: str) -> dict[str, Any]:
    export = settings.get("export") or {}
    include = _csv(args.include) or export.get("include") or ["accepted", "needs_review"]
    return {
        "title": args.title or export.get("title") or default_title,
        "subtitle": args.subtitle or export.get("subtitle") or "",
        "statuses": None if include == ["all"] else tuple(include),
        "shuffle_questions": args.shuffle or bool(export.get("shuffle", False)),
        "shuffle_options": args.shuffle or bool(export.get("shuffle", False)),
        "seed": args.seed,
        "formats": _csv(args.formats) or export.get("formats") or ["docx", "pdf", "quiz_json"],
        "versions": _csv(args.versions) or export.get("versions") or list(VERSIONS),
    }


def _safe_stem(text: str) -> str:
    """A file-name-safe name, at most 80 characters."""
    import re
    return (re.sub(r"[^\w.+\-]+", "_", text).strip("._") or "questions")[:80]


def _nice_title(stem: str) -> str:
    return stem.replace("_", " ").replace("-", " ").strip().title()


def _print_quality(summary: dict[str, Any]) -> None:
    by = summary.get("by_status", {})
    print(f"Quality: {by.get('accepted', 0)} accepted, {by.get('needs_review', 0)} need review, "
          f"{by.get('rejected', 0)} rejected (average score {summary.get('average_score')}).")


def _review_provider(args, settings):
    if not getattr(args, "model_review", False):
        return None
    name = getattr(args, "provider", None) or settings.get("provider", "ollama")
    if name == "offline":
        raise LLMError("the model review needs a real model (ollama or openai_compatible)")
    return build_provider(name, settings, model=getattr(args, "model", None))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.settings)
        return COMMANDS[args.command](args, settings)
    except (NotesError, LLMError, OptionsError, ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def cmd_sections(args, settings) -> int:
    max_chars = (settings.get("generation") or {}).get("max_section_chars", 3000)
    sections = split_into_sections(load_notes(args.notes), fallback_title=args.notes.stem, max_chars=max_chars)
    # (one file at a time; run it per file to see how each is split)
    for number, section in enumerate(sections, start=1):
        print(f"{number:>3}. {section.label}  ({len(section.text)} chars)")
    print(f"{len(sections)} section(s)")
    return 0


def cmd_generate(args, settings) -> int:
    from .storage import save_json, save_markdown

    generation = settings.get("generation") or {}
    options = GenerationOptions.from_settings(
        generation, types=args.types, difficulty=args.difficulty, total_questions=args.count,
        questions_per_section=args.per_section, mcq_options=args.mcq_options)
    provider_name = args.provider or settings.get("provider", "ollama")
    provider = build_provider(provider_name, settings, model=args.model)
    review = _review_provider(args, settings) if args.model_review else None
    notes = list(args.notes)
    max_files = int(generation.get("max_notes_files", MAX_NOTES_FILES))
    if len(notes) > max_files:
        raise ValueError(f"at most {max_files} notes files can be used in one run (got {len(notes)})")
    stem = _safe_stem(args.name) if args.name else _safe_stem("+".join(p.stem for p in notes))
    out_dir = args.out or (PROJECT_ROOT / settings.get("output_dir", "output") / stem)

    print(f"Notes: {', '.join(str(p) for p in notes)}   Provider: {provider.name} ({provider.model})")
    desc = options.describe()
    print(f"Types: {desc['types']}   Difficulty: {desc['difficulties']}   "
          f"Total: {desc['total'] or str(desc['per_section']) + ' per section'}")
    result = generate_from_files(
        notes, provider, name=args.name or "", max_files=max_files,
        max_section_chars=generation.get("max_section_chars", 3000),
        options=options, review_provider=review,
        on_progress=lambda i, total, s: print(f"  [{i}/{total}] {s.label}", flush=True),
    )
    for error in result.errors:
        print(f"  ! {error}", file=sys.stderr)
    if not result.questions:
        print("No questions were generated.", file=sys.stderr)
        if provider.name == "ollama":
            print("Check that Ollama is running (ollama serve) and the model is pulled (ollama list).", file=sys.stderr)
        if provider.name == "offline":
            print("Offline mode only writes easy and medium questions; try --difficulty mixed.", file=sys.stderr)
        return 1

    json_path = save_json(result, out_dir / f"{stem}.questions.json")
    md_path = save_markdown(result, out_dir / f"{stem}.questions.md")
    print(f"{len(result.questions)} of {result.requested} requested question(s) from {result.sections} section(s); "
          f"{len(result.rejected)} item(s) dropped.")
    from .quality import bank_summary
    _print_quality(bank_summary(result.questions))
    print(f"  data:    {json_path}")
    print(f"  preview: {md_path}")
    if not args.no_export:
        paper = _paper_options(args, settings, args.name or " · ".join(_nice_title(p.stem) for p in notes))
        formats, versions = paper.pop("formats"), paper.pop("versions")
        for path in export_all(result.questions, out_dir, stem, formats=formats, versions=versions, **paper):
            print(f"  export:  {path}")
    return 0


def cmd_check(args, settings) -> int:
    from .evaluate import resolve_sources
    from .storage import load_bank, refresh_bank, save_markdown, write_json

    bank, questions = load_bank(args.bank)
    sources = resolve_sources(questions, bank, args.sources_dir)
    summary = check_bank(questions, sources, review_provider=_review_provider(args, settings))
    write_json(refresh_bank(bank, questions), args.bank)
    save_markdown(questions, args.bank.with_name(args.bank.name.replace(".json", "") + ".md"),
                  title=bank.get("course") or bank.get("source_file") or args.bank.stem)
    print(f"Checked {summary['checked']} question(s); source text found for {sum(q.source_section in sources for q in questions)}.")
    _print_quality(summary)
    print(f"Updated {args.bank}")
    return 0


def cmd_evaluate(args, settings) -> int:
    from .evaluate import evaluate, evaluation_markdown, load_labels, resolve_sources
    from .storage import load_bank, write_json

    bank, questions = load_bank(args.bank)
    findings = load_labels(bank, args.labels)
    if not findings:
        raise ValueError("no human findings: pass --labels or use a bank with spot_check_findings")
    report = evaluate(questions, findings, resolve_sources(questions, bank, args.sources_dir))
    base = args.out or args.bank.with_name(args.bank.name.replace(".questions.json", "").replace(".json", "")
                                           + ".evaluation")
    title = bank.get("course") or bank.get("source_file") or args.bank.stem
    Path(str(base) + ".md").write_text(evaluation_markdown(report, title), encoding="utf-8")
    write_json(report, str(base) + ".json")
    c = report["confusion"]
    print(f"{report['questions']} questions, {report['human_flagged']} flagged by the reviewer.")
    print(f"Checker caught {c['both_flagged']} of them (recall {report['recall']}); "
          f"{c['checker_only']} extra flag(s) (precision {report['precision']}).")
    print(f"Report: {base}.md")
    return 0


def cmd_export(args, settings) -> int:
    from .storage import load_bank

    bank, questions = load_bank(args.bank)
    if args.check:
        from .evaluate import resolve_sources
        _print_quality(check_bank(questions, resolve_sources(questions, bank, args.sources_dir)))
    elif not any(q.quality for q in questions):
        print("Note: this bank has no quality results; add --check to filter out weak questions.")
    stem = args.bank.name.replace(".questions.json", "").replace(".json", "")
    title = bank.get("course") or _nice_title(stem)
    paper = _paper_options(args, settings, _nice_title(title) if title.isupper() else title)
    formats, versions = paper.pop("formats"), paper.pop("versions")
    paper.update(types=_csv(args.types), difficulties=_csv(args.difficulty), limit=args.limit)
    out_dir = args.out or args.bank.parent
    written = export_all(questions, out_dir, stem, formats=formats, versions=versions, **paper)
    for path in written:
        print(f"  export:  {path}")
    return 0


COMMANDS = {"generate": cmd_generate, "check": cmd_check, "evaluate": cmd_evaluate,
            "export": cmd_export, "sections": cmd_sections}
