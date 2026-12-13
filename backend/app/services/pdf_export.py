from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


# One free font (SIL Open Font License) with Latin letters, Hindi and the rupee sign.
FONT_NAME = "NotoSansDevanagari"
FONT_FILE = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "NotoSansDevanagari.ttf"
GREY = "#555555"


def _font() -> TTFont:
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_FILE)))
    return pdfmetrics.getFont(FONT_NAME)


def _text(value: str) -> str:
    """Prepare text for the PDF. A letter the font does not have becomes a question mark."""
    known = _font().face.charToGlyph
    return escape("".join(letter if ord(letter) in known or letter.isspace() else "?" for letter in value))


def _style(name: str, **options) -> ParagraphStyle:
    # Shaping joins Hindi letters and vowel signs correctly.
    return ParagraphStyle(name, fontName=FONT_NAME, shaping=True, **options)


def create_summary_pdf(
    document_title: str,
    summary_type: str,
    summary_content: str,
    timezone_name: str = "UTC",
    generation_method: str = "local_extractive_v1",
    details: dict[str, Any] | None = None,
) -> bytes:
    """Create a clean summary PDF entirely in memory."""
    _font()
    title_style = _style("NexusTitle", fontSize=18, leading=24, alignment=TA_CENTER, spaceAfter=12)
    metadata_style = _style("NexusMetadata", fontSize=10, leading=15, textColor=GREY, spaceAfter=6)
    body_style = _style("NexusBody", fontSize=10.5, leading=17, spaceAfter=7)
    quote_style = _style("NexusQuote", fontSize=9, leading=14, textColor=GREY, leftIndent=12, spaceAfter=9)

    try:
        user_timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        user_timezone = ZoneInfo("UTC")
        timezone_name = "UTC"
    exported_at = datetime.now(user_timezone).strftime("%Y-%m-%d %I:%M %p %Z")

    story = [
        Paragraph("NEXUS AI Knowledge Summary", title_style),
        Paragraph(f"Document: {_text(document_title)}", metadata_style),
        Paragraph(f"Summary type: {_text(summary_type.replace('_', ' ').capitalize())}", metadata_style),
        Paragraph(f"Exported: {exported_at} ({_text(timezone_name)})", metadata_style),
        Spacer(1, 8),
    ]
    points = (details or {}).get("points")
    if points:
        for point in points:
            place = f"Page {point['page_number']}: " if point.get("page_number") else ""
            place = f"{point['section']}: " if not place and point.get("section") else place
            story.append(Paragraph(f"• {_text(point['statement'])}", body_style))
            quote = " ".join(point["quote"].split())
            # A statement that only repeats its quote needs the place, not the same words again.
            if " ".join(point["statement"].split()).rstrip(".।") != quote.rstrip(".।"):
                story.append(Paragraph(f"{_text(place)}“{_text(quote)}”", quote_style))
            elif place:
                story.append(Paragraph(_text(place.rstrip(": ")), quote_style))
    else:
        story += [Paragraph(_text(line.strip()), body_style) for line in summary_content.split("\n") if line.strip()]

    if generation_method.startswith("local_ai:"):
        note = (
            "Written by AI on the owner's computer. Each quote was checked to be in the document, "
            "but AI can still misread it. Check important facts against the original."
        )
        if details and details.get("parts_read", 0) < details.get("parts", 0):
            note += f" Only {details['parts_read']} of {details['parts']} parts of the document were read."
    else:
        note = "Basic summary: sentences picked by a fixed rule, without AI. Check important facts against the original."
    story += [Spacer(1, 12), Paragraph(_text(note), metadata_style)]

    output = BytesIO()
    SimpleDocTemplate(
        output, pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"NEXUS AI Summary - {document_title}", author="NEXUS AI",
    ).build(story)
    return output.getvalue()
