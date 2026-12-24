"""Generate a reviewable question bank from every PDF in config/course.json.

This uses the existing Sprint 1 pipeline; it does not fine-tune model weights.
Run with Python after installing requirements.txt. Outputs are checkpointed per PDF.
"""
import argparse
import json
from pathlib import Path

from pypdf import PdfReader

from qgen.export import export_all
from qgen.generator import GenerationResult, generate_from_sections
from qgen.llm.ollama import OllamaProvider
from qgen.models import Question
from qgen.notes import split_into_sections
from qgen.options import GenerationOptions
from qgen.quality import check_bank
from qgen.storage import result_to_dict, save_markdown

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume', action='store_true', help='reuse previously saved per-PDF results')
    args = parser.parse_args()
    config = json.loads((ROOT / "config/course.json").read_text(encoding="utf-8"))
    out = ROOT / config["output_dir"]
    out.mkdir(parents=True, exist_ok=True)
    extracted = out / "extracted"
    extracted.mkdir(exist_ok=True)
    provider = OllamaProvider(config["model"], temperature=0.2, timeout=180)
    combined = GenerationResult(source_file=config["name"], provider=provider.name, model=provider.model)
    inventory = []
    for source in sorted((ROOT / config["notes_dir"]).glob("*.pdf")):
        reader = PdfReader(source)
        sections, pages = [], []
        total_sections = 0
        selected_pages = config.get('selected_pages', {}).get(source.name)
        for number, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            pages.append(f"## Page {number}\n\n{text}")
            title = f"{config['name']} / {source.stem} / page {number}"
            page_sections = split_into_sections(text, fallback_title=title, max_chars=3000)
            total_sections += len(page_sections)
            if not selected_pages or number in selected_pages:
                sections.extend(page_sections)
        (extracted / f"{source.stem}.md").write_text("\n\n".join(pages), encoding="utf-8")
        # Sample substantial sections throughout the document for the first review batch.
        candidates = [s for s in sections if len(s.text) >= 900] or sections
        limit = config.get("max_sections_per_document")
        if not selected_pages and limit and len(candidates) > limit:
            indices = [round(i * (len(candidates) - 1) / (limit - 1)) for i in range(limit)] if limit > 1 else [0]
            sections = [candidates[i] for i in indices]
        print(f"\n{source.name}: {len(reader.pages)} pages, {len(sections)} sections", flush=True)
        saved = out / f"{source.stem}.questions.json"
        if args.resume and saved.exists():
            previous = json.loads(saved.read_text(encoding='utf-8'))
            if previous['model'] != provider.model:
                raise ValueError('Saved model differs from configured model; rerun without --resume.')
            result = GenerationResult(source_file=source.name, provider=previous['provider'], model=previous['model'],
                                      sections=previous['summary']['sections'],
                                      questions=[Question.from_dict(q) for q in previous['questions']],
                                      rejected=previous['rejected'], errors=previous['errors'],
                                      source_texts=previous.get('source_texts') or {})
            print('Reusing saved questions (run without --resume after changing source/config).', flush=True)
        else:
            # Question types, difficulty mix and counts come from the "generation" block in course.json.
            options = GenerationOptions.from_settings(config.get("generation") or {"questions_per_section": 3})
            result = generate_from_sections(
                sections, provider, source_file=source.name, options=options,
                on_progress=lambda i, total, section: print(f"  {i}/{total}: {section.label}", flush=True),
            )
        data = result_to_dict(result)
        data.update(course=config["name"], review_status="needs_review", total_source_sections=total_sections,
                    processed_sections=[s.label for s in sections])
        (out / f"{source.stem}.questions.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        save_markdown(result, out / f"{source.stem}.questions.md")
        inventory.append(dict(file=source.name, pages=len(reader.pages), total_source_sections=total_sections,
                              processed_sections=[s.label for s in sections], questions=len(result.questions),
                              rejected=len(result.rejected), errors=result.errors))
        combined.sections += result.sections
        combined.questions.extend(result.questions)
        combined.rejected.extend(result.rejected)
        combined.errors.extend(result.errors)
        combined.source_texts.update(result.source_texts)
        print(f"Saved {len(result.questions)} questions; {len(result.rejected)} rejected; {len(result.errors)} errors", flush=True)
        data = result_to_dict(combined)
        data.update(course=config["name"], review_status="needs_review", sources=inventory)
        (out / "course.questions.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        save_markdown(combined, out / "course.questions.md")
    # Re-check the whole course together (catches near-duplicates across PDFs), then write the papers.
    check_bank(combined.questions, combined.source_texts)
    data = result_to_dict(combined)
    data.update(course=config["name"], review_status="needs_review", sources=inventory)
    (out / "course.questions.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    save_markdown(combined, out / "course.questions.md")
    export = config.get("export") or {}
    for path in export_all(combined.questions, out / "papers", "course",
                           formats=export.get("formats", ["docx", "pdf", "quiz_json"]),
                           title=export.get("title") or config["name"].title(),
                           subtitle=export.get("subtitle", "Practice questions"),
                           statuses=tuple(export.get("include", ["accepted", "needs_review"]))):
        print(f"Exported {path}", flush=True)
    print(f"DONE: {len(combined.questions)} questions", flush=True)


if __name__ == "__main__":
    main()
