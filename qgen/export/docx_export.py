"""Word (.docx) papers: a student copy without answers and a teacher copy with them."""
from __future__ import annotations

from pathlib import Path

from .paper import Paper, PaperItem, is_rtl, review_notes, tag_line

ACCENT = (0x1F, 0x4E, 0x79)
MUTED = (0x59, 0x6A, 0x77)
GREEN = (0x1B, 0x6E, 0x3A)
AMBER = (0x9A, 0x5B, 0x00)


def write_docx(paper: Paper, path: str | Path, version: str = "student") -> Path:
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm, Pt, RGBColor
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Word export needs python-docx: pip install python-docx") from exc

    teacher = version == "teacher"
    doc = Document()
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)  # A4
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(2.0))
    section.top_margin = section.bottom_margin = Cm(1.8)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(2)

    def para(text: str = "", *, bold=False, italic=False, size=None, color=None, align=None,
             space_before=0, space_after=2, indent_cm=0.0, keep_next=False):
        p = doc.add_paragraph()
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(space_before), Pt(space_after)
        if indent_cm:
            fmt.left_indent = Cm(indent_cm)
        fmt.keep_with_next = keep_next
        if align:
            p.alignment = align
        if text:
            add_run(p, text, bold=bold, italic=italic, size=size, color=color)
        if is_rtl(text) or (paper.rtl and not text):
            _set_rtl(p)
        return p

    def add_run(p, text, *, bold=False, italic=False, size=None, color=None):
        run = p.add_run(text)
        run.bold, run.italic = bold, italic
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = RGBColor(*color)
        if is_rtl(text):
            _set_run_rtl(run)
        return run

    # Header and footer.
    header = section.header.paragraphs[0]
    header.text = ""
    add_run(header, paper.title, size=9, color=MUTED)
    add_run(header, "    " + ("TEACHER COPY - contains answers" if teacher else "Student copy"),
            bold=teacher, size=9, color=AMBER if teacher else MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(footer, "Page ", size=9, color=MUTED)
    _add_page_field(footer)

    # Title block.
    para(paper.title, bold=True, size=18, color=ACCENT, space_after=2)
    if paper.subtitle:
        para(paper.subtitle, size=11, color=MUTED, space_after=6)
    if teacher:
        para(f"Teacher copy with answers · {paper.total} questions · {paper.date}", italic=True,
             color=AMBER, space_after=8)
    else:
        para(f"Name: ______________________________    Date: ______________    "
             f"Score: ______ / {paper.total}", space_before=6, space_after=10)

    for part_title, instructions, items in paper.parts:
        para(part_title, bold=True, size=13, color=ACCENT, space_before=10, space_after=1, keep_next=True)
        if instructions:
            para(instructions, italic=True, color=MUTED, space_after=6, keep_next=True)
        for item in items:
            _write_item(item, para, add_run, teacher)

    if teacher and paper.items:
        doc.add_page_break()
        para("Answer key", bold=True, size=14, color=ACCENT, space_after=6)
        table = doc.add_table(rows=1, cols=4)
        table.style = "Light Grid Accent 1"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for cell, label in zip(table.rows[0].cells, ("No.", "Answer", "Topic", "Difficulty")):
            cell.text = label
        for item in paper.items:
            row = table.add_row().cells
            row[0].text = str(item.number)
            row[1].text = _shorten(item.answer_text, 90)
            row[2].text = item.question.topic
            row[3].text = item.question.difficulty
        for row in table.rows:
            for cell, width in zip(row.cells, (Cm(1.4), Cm(8.0), Cm(5.5), Cm(2.3))):
                cell.width = width

    path = Path(path)
    doc.save(str(path))
    return path


def _write_item(item: PaperItem, para, add_run, teacher: bool) -> None:
    from docx.shared import Pt  # noqa: F401  (imported for side effects in some python-docx versions)

    q = item.question
    p = para(space_before=8, space_after=3, keep_next=True)
    add_run(p, f"{item.number}. ", bold=True)
    add_run(p, q.question)
    if q.type == "mcq":
        for i, option in enumerate(item.options):
            letter = chr(65 + i)
            correct = teacher and option == q.answer
            p = para(indent_cm=0.8, space_after=1, keep_next=i < len(item.options) - 1)
            add_run(p, f"{letter}.  ", bold=True)
            add_run(p, option, bold=correct, color=GREEN if correct else None)
            if correct:
                add_run(p, "   ✓ correct", bold=True, color=GREEN, size=9)
    elif q.type == "true_false":
        p = para(indent_cm=0.8, space_after=1)
        if teacher:
            add_run(p, "True", bold=q.answer == "True", color=GREEN if q.answer == "True" else None)
            add_run(p, "   /   ")
            add_run(p, "False", bold=q.answer == "False", color=GREEN if q.answer == "False" else None)
        else:
            add_run(p, "True        False")
    elif not teacher:
        for _ in range(3):
            _rule_line(para(indent_cm=0.8, space_before=12, space_after=0))

    if teacher:
        if q.type != "mcq":
            p = para(indent_cm=0.8, space_before=2, space_after=1)
            add_run(p, "Answer: ", bold=True, color=GREEN)
            add_run(p, q.answer, color=GREEN)
        if q.explanation:
            p = para(indent_cm=0.8, space_after=1)
            add_run(p, "Why: ", bold=True, size=10, color=MUTED)
            add_run(p, q.explanation, italic=True, size=10, color=MUTED)
        para(tag_line(q, item.show_source), size=9, color=MUTED, indent_cm=0.8, space_after=1)
        for note in review_notes(q):
            p = para(indent_cm=0.8, space_after=1)
            add_run(p, "Check: ", bold=True, size=9, color=AMBER)
            add_run(p, note, size=9, color=AMBER)


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _add_page_field(paragraph) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            element = OxmlElement("w:fldChar")
            element.set(qn("w:fldCharType"), kind)
        else:
            element = OxmlElement("w:instrText")
            element.set(qn("xml:space"), "preserve")
            element.text = text
        run._r.append(element)


def _set_rtl(paragraph) -> None:
    from docx.oxml import OxmlElement

    p_pr = paragraph._p.get_or_add_pPr()
    if p_pr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bidi") is None:
        p_pr.append(OxmlElement("w:bidi"))


def _set_run_rtl(run) -> None:
    from docx.oxml import OxmlElement

    r_pr = run._r.get_or_add_rPr()
    r_pr.append(OxmlElement("w:rtl"))


def _rule_line(paragraph) -> None:
    """Fill a paragraph with a light writing line (a tab with an underscore leader)."""
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.shared import Cm, RGBColor

    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(16.2), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.LINES)
    run = paragraph.add_run("\t")
    run.font.color.rgb = RGBColor(0xBF, 0xC7, 0xCF)
