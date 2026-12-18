"""Build the handbook PDF and DOCX, and the revision guide, from docs/handbook/*.md.

Uses only reportlab and python-docx, which the backend already depends on, so the build costs nothing.
Run from the backend folder: .venv/Scripts/python.exe ../scripts/build_handbook.py
It understands the Markdown the handbook uses: headings, paragraphs, lists, tables, code blocks,
bold, inline code and links. Anything else is printed as plain text.
"""

import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parent.parent
HANDBOOK = ROOT / "docs" / "handbook"
OUTPUT = HANDBOOK / "output"
CHAPTERS = [
    "README.md",
    "01-architecture.md",
    "02-technologies.md",
    "03-modules.md",
    "04-ai.md",
    "05-reliability-and-security.md",
    "06-interview-questions.md",
    "implementation-log.md",
]
GUIDE = ["revision-guide.md"]
DEVANAGARI = re.compile(r"[\u0900-\u097F]+")
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


@dataclass
class Block:
    kind: str  # heading, para, bullet, number, table, code
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)


def parse(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
        elif stripped.startswith("```"):
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            blocks.append(Block("code", "\n".join(body)))
            i += 1
        elif stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append(Block("heading", stripped[level:].strip(), level))
            i += 1
        elif stripped.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [cell.strip() for cell in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells if cell):
                    rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=rows))
        elif re.match(r"(\s*)([-*]|\d+\.)\s+", line):
            match = re.match(r"(\s*)([-*]|\d+\.)\s+(.*)", line)
            indent, marker, text = match.groups()
            i += 1
            while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"\s*([-*]|\d+\.)\s+", lines[i]):
                text += " " + lines[i].strip()
                i += 1
            kind = "bullet" if marker in "-*" else "number"
            blocks.append(Block(kind, text, level=len(indent) // 2))
        else:
            text = [stripped]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"\s*(#|\||```|[-*]\s|\d+\.\s)", lines[i]):
                text.append(lines[i].strip())
                i += 1
            blocks.append(Block("para", " ".join(text)))
    return blocks


def pieces(text: str):
    """Yield (text, style) for inline Markdown: style is '', 'bold' or 'code'."""
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            yield part[2:-2], "bold"
        elif part.startswith("`") and part.endswith("`"):
            yield part[1:-1], "code"
        elif part.startswith("["):
            yield re.match(r"\[([^\]]+)\]", part).group(1), ""
        else:
            yield part, ""


def read(names: list[str]) -> list[tuple[str, list[Block]]]:
    return [(name, parse((HANDBOOK / name).read_text(encoding="utf-8"))) for name in names]


# ---------- PDF ----------

def build_pdf(title: str, subtitle: str, chapters, target: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

    fonts = Path("C:/Windows/Fonts")
    noto = ROOT / "backend" / "app" / "assets" / "fonts" / "NotoSansDevanagari.ttf"
    if (fonts / "segoeui.ttf").exists():
        pdfmetrics.registerFont(TTFont("Body", str(fonts / "segoeui.ttf")))
        pdfmetrics.registerFont(TTFont("Body-Bold", str(fonts / "segoeuib.ttf")))
        pdfmetrics.registerFont(TTFont("Mono", str(fonts / "consola.ttf")))
    else:
        for name in ("Body", "Body-Bold", "Mono"):
            pdfmetrics.registerFont(TTFont(name, str(noto)))
    pdfmetrics.registerFont(TTFont("Hindi", str(noto)))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body", boldItalic="Body-Bold")

    ink = colors.HexColor("#0b1220")
    accent = colors.HexColor("#2457d6")
    base = ParagraphStyle("base", fontName="Body", fontSize=10, leading=14.5, textColor=ink, spaceAfter=5)
    styles = {
        1: ParagraphStyle("h1", base, fontName="Body-Bold", fontSize=20, leading=25, spaceBefore=4, spaceAfter=10, textColor=accent),
        2: ParagraphStyle("h2", base, fontName="Body-Bold", fontSize=14, leading=18, spaceBefore=12, spaceAfter=6),
        3: ParagraphStyle("h3", base, fontName="Body-Bold", fontSize=11.5, leading=15, spaceBefore=9, spaceAfter=4),
    }
    cell = ParagraphStyle("cell", base, fontSize=8.5, leading=11.5, spaceAfter=0)
    code = ParagraphStyle("code", base, fontName="Mono", fontSize=8, leading=10.5, backColor=colors.HexColor("#f2f4f8"), borderPadding=5, spaceBefore=4, spaceAfter=8)

    def markup(text: str) -> str:
        out = []
        for part, style in pieces(text):
            safe = DEVANAGARI.sub(lambda m: f'<font name="Hindi">{m.group(0)}</font>', escape(part))
            if style == "bold":
                out.append(f"<b>{safe}</b>")
            elif style == "code":
                out.append(f'<font name="Mono" size="8.5" color="#7a2e0e">{safe}</font>')
            else:
                out.append(safe)
        return "".join(out)

    class Doc(SimpleDocTemplate):
        def afterFlowable(self, flowable):
            level = getattr(flowable, "outline_level", None)
            if level is not None:
                key = f"h{id(flowable)}"
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(flowable.getPlainText(), key, level=level, closed=level > 0)

    def page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Body", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(18 * mm, 10 * mm, title)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, str(doc.page))
        canvas.restoreState()

    width = A4[0] - 36 * mm
    story = [
        Spacer(1, 60 * mm),
        Paragraph(escape(title), ParagraphStyle("t", styles[1], fontSize=30, leading=36, alignment=TA_CENTER)),
        Paragraph(escape(subtitle), ParagraphStyle("s", base, fontSize=12, alignment=TA_CENTER, textColor=colors.grey)),
        Spacer(1, 10 * mm),
        Paragraph(f"Built {date.today():%d %B %Y} from docs/handbook", ParagraphStyle("d", base, alignment=TA_CENTER, textColor=colors.grey)),
        PageBreak(),
    ]
    for number, (_, blocks) in enumerate(chapters):
        if number:
            story.append(PageBreak())
        for block in blocks:
            if block.kind == "heading":
                paragraph = Paragraph(markup(block.text), styles[min(block.level, 3)])
                paragraph.outline_level = min(block.level, 3) - 1
                story.append(paragraph)
            elif block.kind == "para":
                story.append(Paragraph(markup(block.text), base))
            elif block.kind in ("bullet", "number"):
                bullet = "•" if block.kind == "bullet" else ""
                indent = 12 + 12 * block.level
                style = ParagraphStyle("li", base, leftIndent=indent, bulletIndent=indent - 9, spaceAfter=2.5)
                story.append(Paragraph(markup(block.text), style, bulletText=bullet or None) if bullet else Paragraph(markup(block.text), style))
            elif block.kind == "code":
                story.append(Preformatted(block.text, code))
            elif block.kind == "table" and block.rows:
                columns = max(len(row) for row in block.rows)
                rows = [row + [""] * (columns - len(row)) for row in block.rows]
                lengths = [max(min(len(row[c]), 60) for row in rows) + 4 for c in range(columns)]
                widths = [width * length / sum(lengths) for length in lengths]
                data = [[Paragraph(markup(f"**{text}**" if r == 0 and text else text), cell) for text in row] for r, row in enumerate(rows)]
                table = Table(data, colWidths=widths, repeatRows=1)
                table.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d1de")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eefb")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]))
                story += [table, Spacer(1, 6)]
    document = Doc(str(target), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title=title, author="Nexus AI")
    document.build(story, onFirstPage=lambda c, d: None, onLaterPages=page)


# ---------- DOCX ----------

def build_docx(title: str, subtitle: str, chapters, target: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    document = Document()
    normal = document.styles["Normal"]
    normal.font.name = "Segoe UI"
    normal.font.size = Pt(10)

    def runs(paragraph, text: str, size: float | None = None) -> None:
        for part, style in pieces(text):
            run = paragraph.add_run(part)
            if style == "bold":
                run.bold = True
            elif style == "code":
                run.font.name = "Consolas"
                run.font.color.rgb = RGBColor(0x7A, 0x2E, 0x0E)
            if size:
                run.font.size = Pt(size)

    heading = document.add_heading(title, 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    line = document.add_paragraph(subtitle)
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    built = document.add_paragraph(f"Built {date.today():%d %B %Y} from docs/handbook")
    built.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for _, blocks in chapters:
        document.add_page_break()
        for block in blocks:
            if block.kind == "heading":
                runs(document.add_heading("", min(block.level, 3)), block.text)
            elif block.kind == "para":
                runs(document.add_paragraph(), block.text)
            elif block.kind in ("bullet", "number"):
                style = "List Bullet" if block.kind == "bullet" else "List Number"
                if block.level:
                    style += " 2"
                runs(document.add_paragraph(style=style), block.text)
            elif block.kind == "code":
                paragraph = document.add_paragraph()
                run = paragraph.add_run(block.text)
                run.font.name = "Consolas"
                run.font.size = Pt(8.5)
            elif block.kind == "table" and block.rows:
                columns = max(len(row) for row in block.rows)
                table = document.add_table(rows=0, cols=columns)
                table.style = "Table Grid"
                for r, row in enumerate(block.rows):
                    cells = table.add_row().cells
                    for c in range(columns):
                        text = row[c] if c < len(row) else ""
                        paragraph = cells[c].paragraphs[0]
                        runs(paragraph, f"**{text}**" if r == 0 and text else text, size=8.5)
                document.add_paragraph()
    document.core_properties.title = title
    document.core_properties.author = "Nexus AI"
    document.save(str(target))


def main() -> None:
    OUTPUT.mkdir(exist_ok=True)
    jobs = [
        ("Nexus AI technical handbook", "Architecture, technologies, modules, AI, security, interview questions and the implementation log", CHAPTERS, "nexus-ai-handbook"),
        ("Nexus AI revision guide", "The handbook in short, for the day before an interview", GUIDE, "nexus-ai-revision-guide"),
    ]
    for title, subtitle, names, stem in jobs:
        chapters = read(names)
        build_pdf(title, subtitle, chapters, OUTPUT / f"{stem}.pdf")
        build_docx(title, subtitle, chapters, OUTPUT / f"{stem}.docx")
        print(f"Built {stem}.pdf and {stem}.docx")


if __name__ == "__main__":
    sys.exit(main())
