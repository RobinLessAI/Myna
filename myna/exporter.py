"""Export von Transkript und Zusammenfassung als Word, PDF, Markdown oder Text."""
from __future__ import annotations

import re
from pathlib import Path

FORMATS = {
    "Word-Dokument (*.docx)": ".docx",
    "PDF-Dokument (*.pdf)": ".pdf",
    "Markdown (*.md)": ".md",
    "Textdatei (*.txt)": ".txt",
}


def export(markdown_text: str, path: str | Path, title: str = "") -> Path:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        to_docx(markdown_text, path, title)
    elif ext == ".pdf":
        to_pdf(markdown_text, path, title)
    elif ext == ".md":
        path.write_text((f"# {title}\n\n" if title else "") + markdown_text, encoding="utf-8")
    else:
        path.write_text((f"{title}\n\n" if title else "") + to_plain(markdown_text), encoding="utf-8")
    return path


def qt_markdown(md: str) -> str:
    """Bereitet Markdown für die Qt-Anzeige vor.

    Ein Stichpunkt, der mit einem Datum beginnt („- 15. Februar“), würde sonst als
    verschachtelte nummerierte Liste dargestellt. Der Punkt wird daher maskiert.
    """
    return re.sub(r"^(\s*[-*+]\s+)(\d+)\.(\s)", r"\1\2\\.\3", md, flags=re.M)


def to_plain(md: str) -> str:
    text = re.sub(r"^#{1,6}\s*", "", md, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"\1", text)
    return text


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------
_INLINE = re.compile(r"(\*\*.+?\*\*|(?<!\*)\*(?!\s)[^*]+?(?<!\s)\*(?!\*))")


def _add_inline(paragraph, text: str) -> None:
    for part in _INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            paragraph.add_run(part[1:-1]).italic = True
        else:
            paragraph.add_run(part)


def _is_table_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", line))


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def to_docx(md: str, path: Path, title: str = "") -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    if title:
        doc.add_heading(title, level=0)

    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        # Tabelle
        if stripped.startswith("|") and i + 1 < len(lines) and _is_table_sep(lines[i + 1]):
            header = _cells(line)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            table = doc.add_table(rows=1 + len(rows), cols=len(header))
            table.style = "Table Grid"
            for c, txt in enumerate(header):
                cell = table.rows[0].cells[c]
                cell.text = ""
                cell.paragraphs[0].add_run(txt.replace("**", "")).bold = True
            for r, row in enumerate(rows, 1):
                for c in range(len(header)):
                    cell = table.rows[r].cells[c]
                    cell.text = ""
                    _add_inline(cell.paragraphs[0], row[c] if c < len(row) else "")
            doc.add_paragraph()
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            doc.add_heading(m.group(2).replace("**", ""), level=min(len(m.group(1)), 4))
        elif re.match(r"^[-*+]\s+\[[ xX]\]\s+", stripped):
            done = stripped[3].lower() == "x"
            p = doc.add_paragraph(style="List Bullet")
            p.add_run("☑ " if done else "☐ ")
            _add_inline(p, re.sub(r"^[-*+]\s+\[[ xX]\]\s+", "", stripped))
        elif re.match(r"^[-*+]\s+", stripped):
            level = (len(line) - len(line.lstrip())) // 2
            p = doc.add_paragraph(style="List Bullet 2" if level else "List Bullet")
            _add_inline(p, re.sub(r"^[-*+]\s+", "", stripped))
        elif re.match(r"^\d+[.)]\s+", stripped):
            p = doc.add_paragraph(style="List Number")
            _add_inline(p, re.sub(r"^\d+[.)]\s+", "", stripped))
        elif re.match(r"^(-{3,}|\*{3,})$", stripped):
            pass
        elif stripped:
            _add_inline(doc.add_paragraph(), stripped)
        i += 1
    doc.save(str(path))


# ---------------------------------------------------------------------------
# PDF (über Qt – keine zusätzliche Bibliothek nötig)
# ---------------------------------------------------------------------------
def to_pdf(md: str, path: Path, title: str = "") -> None:
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    writer = QPdfWriter(str(path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                     QMarginsF(20, 20, 20, 20), QPageLayout.Millimeter))
    writer.setResolution(300)
    doc = QTextDocument()
    doc.setDefaultStyleSheet("table { border-collapse: collapse; } td, th { padding: 4px; }")
    doc.setMarkdown(qt_markdown((f"# {title}\n\n" if title else "") + md))
    doc.print_(writer)
