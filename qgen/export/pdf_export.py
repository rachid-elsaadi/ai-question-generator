"""PDF papers for printing: a student copy without answers and a teacher copy with them.

Uses reportlab. For Arabic notes, install ``arabic-reshaper`` and ``python-bidi``
so letters join and run right to left; a font with Arabic letters (Arial on
Windows, DejaVu Sans or Noto on Linux) is picked up automatically.
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from .paper import Paper, PaperItem, is_rtl, review_notes, tag_line

_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/ariali.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
]


def _register_fonts() -> tuple[str, str, str]:
    """Register a Unicode TrueType font if one is installed; fall back to Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.fonts import addMapping

    for regular, bold, italic in _FONT_CANDIDATES:
        if all(Path(p).is_file() for p in (regular, bold, italic)):
            try:
                pdfmetrics.registerFont(TTFont("QGen", regular))
                pdfmetrics.registerFont(TTFont("QGen-Bold", bold))
                pdfmetrics.registerFont(TTFont("QGen-Italic", italic))
                addMapping("QGen", 0, 0, "QGen")
                addMapping("QGen", 1, 0, "QGen-Bold")
                addMapping("QGen", 0, 1, "QGen-Italic")
                addMapping("QGen", 1, 1, "QGen-Bold")
                return "QGen", "QGen-Bold", "QGen-Italic"
            except Exception:  # a broken font file: try the next one
                continue
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


def _shape(text: str) -> str:
    """Join and reorder Arabic letters for display when the helper packages are installed."""
    if not is_rtl(text):
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return text
    return get_display(arabic_reshaper.reshape(text))


def write_pdf(paper: Paper, path: str | Path, version: str = "student") -> Path:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                        TableStyle)
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("PDF export needs reportlab: pip install reportlab") from exc

    teacher = version == "teacher"
    regular, bold, italic = _register_fonts()
    accent, muted = colors.HexColor("#1F4E79"), colors.HexColor("#596A77")
    green, amber, rule = colors.HexColor("#1B6E3A"), colors.HexColor("#9A5B00"), colors.HexColor("#BFC7CF")
    align = TA_RIGHT if paper.rtl else TA_LEFT

    def style(name, **kw):
        base = dict(fontName=regular, fontSize=11, leading=15, alignment=align)
        base.update(kw)
        return ParagraphStyle(name, **base)

    s_title = style("title", fontName=bold, fontSize=18, leading=22, textColor=accent, spaceAfter=2)
    s_sub = style("sub", textColor=muted, spaceAfter=6)
    s_part = style("part", fontName=bold, fontSize=13, leading=17, textColor=accent, spaceBefore=10)
    s_instr = style("instr", fontName=italic, textColor=muted, spaceAfter=4)
    s_q = style("q", spaceBefore=8, spaceAfter=3)
    s_opt = style("opt", leftIndent=0.8 * cm, spaceAfter=1)
    s_note = style("note", fontSize=9.5, leading=12.5, leftIndent=0.8 * cm, textColor=muted, spaceAfter=1)
    s_ans = style("ans", leftIndent=0.8 * cm, textColor=green, spaceBefore=2, spaceAfter=1)
    s_warn = style("warn", fontSize=9, leading=12, leftIndent=0.8 * cm, textColor=amber, spaceAfter=1)
    s_cell = style("cell", fontSize=9.5, leading=12)

    def t(text: str) -> str:
        return escape(_shape(text))

    story = [Paragraph(t(paper.title), s_title)]
    if paper.subtitle:
        story.append(Paragraph(t(paper.subtitle), s_sub))
    if teacher:
        story.append(Paragraph(f"<font color='#9A5B00'><i>Teacher copy with answers · {paper.total} questions · "
                               f"{paper.date}</i></font>", s_sub))
    else:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"Name: ____________________________&nbsp;&nbsp;&nbsp; Date: ____________"
                               f"&nbsp;&nbsp;&nbsp; Score: ______ / {paper.total}", style("name", spaceAfter=8)))

    for part_title, instructions, items in paper.parts:
        story.append(Paragraph(t(part_title), s_part))
        if instructions:
            story.append(Paragraph(t(instructions), s_instr))
        for item in items:
            story.append(KeepTogether(_item_flowables(item, teacher, t, s_q, s_opt, s_ans, s_note, s_warn,
                                                      Paragraph, Spacer, Table, TableStyle, rule, cm)))

    if teacher and paper.items:
        story.append(PageBreak())
        story.append(Paragraph("Answer key", s_title))
        rows = [[Paragraph(f"<b>{h}</b>", s_cell) for h in ("No.", "Answer", "Topic", "Difficulty")]]
        for item in paper.items:
            answer = item.answer_text if len(item.answer_text) <= 90 else item.answer_text[:89] + "…"
            rows.append([Paragraph(str(item.number), s_cell), Paragraph(t(answer), s_cell),
                         Paragraph(t(item.question.topic), s_cell), Paragraph(item.question.difficulty, s_cell)])
        table = Table(rows, colWidths=[1.2 * cm, 8.4 * cm, 4.9 * cm, 2.5 * cm], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E3ECF5")),
            ("GRID", (0, 0), (-1, -1), 0.4, rule),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
        ]))
        story.append(table)

    label = "TEACHER COPY - contains answers" if teacher else "Student copy"

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFont(regular, 8.5)
        canvas.setFillColor(muted)
        canvas.drawString(2 * cm, A4[1] - 1.2 * cm, _shape(paper.title)[:90])
        canvas.setFillColor(amber if teacher else muted)
        canvas.drawRightString(A4[0] - 2 * cm, A4[1] - 1.2 * cm, label)
        canvas.setFillColor(muted)
        canvas.drawCentredString(A4[0] / 2, 1.1 * cm, f"Page {doc.page}")
        canvas.restoreState()

    path = Path(path)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.9 * cm,
                            bottomMargin=1.8 * cm, title=paper.title,
                            author="AI Question Generator", subject=label)
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return path


def _item_flowables(item: PaperItem, teacher, t, s_q, s_opt, s_ans, s_note, s_warn,
                    Paragraph, Spacer, Table, TableStyle, rule, cm):
    q = item.question
    out = [Paragraph(f"<b>{item.number}.</b> {t(q.question)}", s_q)]
    if q.type == "mcq":
        for i, option in enumerate(item.options):
            text = f"<b>{chr(65 + i)}.</b>&nbsp;&nbsp;{t(option)}"
            if teacher and option == q.answer:
                text = f"<font color='#1B6E3A'><b>{chr(65 + i)}.&nbsp;&nbsp;{t(option)}&nbsp;&nbsp;✓</b></font>"
            out.append(Paragraph(text, s_opt))
    elif q.type == "true_false":
        if teacher:
            marks = [f"<font color='#1B6E3A'><b>{w} ✓</b></font>" if q.answer == w else w for w in ("True", "False")]
            out.append(Paragraph("&nbsp;&nbsp;&nbsp;/&nbsp;&nbsp;&nbsp;".join(marks), s_opt))
        else:
            out.append(Paragraph("True&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;False", s_opt))
    elif not teacher:
        lines = Table([[""]] * 3, colWidths=[16 * cm], rowHeights=[0.85 * cm] * 3)
        lines.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, rule), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        out.append(lines)
    if teacher:
        if q.type != "mcq":
            out.append(Paragraph(f"<b>Answer:</b> {t(q.answer)}", s_ans))
        if q.explanation:
            out.append(Paragraph(f"<b>Why:</b> <i>{t(q.explanation)}</i>", s_note))
        out.append(Paragraph(t(tag_line(q, item.show_source)), s_note))
        for note in review_notes(q):
            out.append(Paragraph(f"<b>Check:</b> {t(note)}", s_warn))
    out.append(Spacer(1, 2))
    return out
