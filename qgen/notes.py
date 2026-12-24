"""Load lecture notes and split them into sections that fit in one prompt."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_EXTENSIONS = (".md", ".markdown", ".txt", ".pdf", ".docx")

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


class NotesError(Exception):
    """Raised when lecture notes cannot be read."""


@dataclass
class Section:
    title: str   # used as the default topic tag
    text: str
    part: int = 1  # > 1 when a long section was split
    source: str = ""  # the notes file it came from, set when one run uses several files

    @property
    def label(self) -> str:
        label = self.title if self.part == 1 else f"{self.title} (part {self.part})"
        return f"{self.source} / {label}" if self.source else label


def load_notes(path: str | Path) -> str:
    """Return the plain text of a lecture-notes file (.md, .txt, .pdf, .docx)."""
    path = Path(path)
    if not path.is_file():
        raise NotesError(f"notes file not found: {path}")
    suffix = path.suffix.lower()

    if suffix in (".md", ".markdown", ".txt"):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="cp1252", errors="replace")
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise NotesError("reading PDF notes needs pypdf: pip install pypdf") from exc
        reader = PdfReader(str(path))
        text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
    elif suffix == ".docx":
        try:
            import docx
        except ImportError as exc:
            raise NotesError("reading Word notes needs python-docx: pip install python-docx") from exc
        lines = []
        for para in docx.Document(str(path)).paragraphs:
            style = (para.style.name or "") if para.style is not None else ""
            content = para.text.strip()
            if not content:
                lines.append("")
            elif style.startswith("Heading"):
                level = re.sub(r"\D", "", style) or "1"
                lines.append("#" * min(int(level), 6) + " " + content)
            elif style == "Title":
                lines.append("# " + content)
            else:
                lines.append(content)
        text = "\n".join(lines)
    else:
        raise NotesError(
            f"unsupported notes format {suffix!r}; use one of {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise NotesError(f"notes file is empty (or has no extractable text): {path}")
    return text


def split_into_sections(
    text: str,
    *,
    fallback_title: str = "Lecture notes",
    max_chars: int = 3000,
    min_chars: int = 80,
) -> list[Section]:
    """Split notes on Markdown headings; long sections are split on paragraphs.

    Notes without headings become one section (then split by size). Sections
    with fewer than ``min_chars`` characters of body are dropped: there is not
    enough material in them to ask about.
    """
    blocks: list[tuple[str, list[str]]] = [(fallback_title, [])]
    in_fence = False
    for line in text.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else _HEADING.match(line)
        if heading:
            blocks.append((heading.group(2).strip().strip("#").strip(), []))
        else:
            blocks[-1][1].append(line)

    sections: list[Section] = []
    for title, lines in blocks:
        body = "\n".join(lines).strip()
        if len(body) < min_chars:
            continue
        for part, chunk in enumerate(_split_long(body, max_chars), start=1):
            sections.append(Section(title=title, text=chunk, part=part))
    return sections


def _split_long(body: str, max_chars: int) -> list[str]:
    if len(body) <= max_chars:
        return [body]
    chunks: list[str] = []
    current = ""
    for para in re.split(r"\n\s*\n", body):
        para = para.strip()
        if not para:
            continue
        while len(para) > max_chars:  # one enormous paragraph: hard split
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:max_chars])
            para = para[max_chars:]
        if current and len(current) + len(para) + 2 > max_chars:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks
