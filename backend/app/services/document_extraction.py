import csv
import io
import os
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
import pytesseract
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader
from pytesseract import TesseractNotFoundError

from .spreadsheets import MAX_COLUMNS, MAX_FILLED_ROWS, MAX_TOTAL_ROWS
from .upload_limits import (
    UploadLimitError,
    check_image_pixels,
    check_ocr_pages,
    enforce_upload_limits,
)


TESSERACT_CMD = os.getenv("TESSERACT_CMD")
if TESSERACT_CMD:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

MAX_SPREADSHEET_ROWS = MAX_FILLED_ROWS
MIN_NATIVE_PDF_TEXT_CHARACTERS = 40
PDF_RENDER_SCALE = 2.0


class DocumentExtractionError(RuntimeError):
    """Raised when a supported document cannot be converted to text."""


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    extraction_method: str
    item_count: int
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


def _clean_text(parts: list[str]) -> str:
    return "\n\n".join(part.strip() for part in parts if part and part.strip()).strip()


def _ocr_image(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(image, lang="eng").strip()
    except TesseractNotFoundError as error:
        raise DocumentExtractionError(
            "OCR is required for this file, but the Tesseract executable was not found. "
            "Install Tesseract and set TESSERACT_CMD in backend/.env."
        ) from error


def _ocr_pdf_page(page: pdfium.PdfPage) -> str:
    width, height = page.get_size()
    check_image_pixels(width * PDF_RENDER_SCALE, height * PDF_RENDER_SCALE)
    # Rendering decodes embedded images at their full size, whatever the page size.
    for image in page.get_objects(filter=[pdfium_raw.FPDF_PAGEOBJ_IMAGE]):
        check_image_pixels(*image.get_px_size())
    return _ocr_image(page.render(scale=PDF_RENDER_SCALE).to_pil())


def _extract_pdf(file_path: Path) -> ExtractionResult:
    try:
        reader = PdfReader(str(file_path))
        page_count = len(reader.pages)
    except Exception as error:
        raise DocumentExtractionError("The PDF could not be opened") from error

    page_texts = [(page.extract_text() or "").strip() for page in reader.pages]
    ocr_indexes = [
        index for index, text in enumerate(page_texts)
        if len(text) < MIN_NATIVE_PDF_TEXT_CHARACTERS
    ]
    # Checked before any OCR starts, so an oversized scan costs no OCR time.
    check_ocr_pages(len(ocr_indexes))

    if ocr_indexes:
        try:
            rendered_pdf = pdfium.PdfDocument(str(file_path))
        except Exception as error:
            raise DocumentExtractionError("The PDF could not be opened") from error
        try:
            for index in ocr_indexes:
                try:
                    page_texts[index] = _ocr_pdf_page(rendered_pdf[index]) or page_texts[index]
                except (DocumentExtractionError, UploadLimitError):
                    raise
                except Exception as error:
                    raise DocumentExtractionError(
                        f"OCR failed for PDF page {index + 1}"
                    ) from error
        finally:
            rendered_pdf.close()

    ocr_pages = [index + 1 for index in ocr_indexes]
    pages = [
        f"--- Page {number} ---\n{text}"
        for number, text in enumerate(page_texts, start=1)
    ]

    text = _clean_text(pages)
    if not text:
        raise DocumentExtractionError("No readable text was found in the PDF")

    warnings: list[str] = []
    method = "pypdf"
    if ocr_pages:
        method = "pypdf+tesseract_ocr"
        warnings.append(
            "OCR was used on PDF page(s): " + ", ".join(map(str, ocr_pages))
        )

    return ExtractionResult(
        text=text,
        extraction_method=method,
        item_count=page_count,
        page_count=page_count,
        warnings=warnings,
    )


def _extract_image(file_path: Path) -> ExtractionResult:
    try:
        with Image.open(file_path) as image:
            text = _ocr_image(image.convert("RGB"))
    except DocumentExtractionError:
        raise
    except Exception as error:
        raise DocumentExtractionError("The image could not be read") from error

    if not text:
        raise DocumentExtractionError("OCR did not find readable text in the image")

    return ExtractionResult(
        text=text,
        extraction_method="tesseract_ocr",
        item_count=1,
        page_count=1,
    )


def _extract_docx(file_path: Path) -> ExtractionResult:
    try:
        document = Document(str(file_path))
    except Exception as error:
        raise DocumentExtractionError("The DOCX file could not be opened") from error

    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))

    text = _clean_text(parts)
    if not text:
        raise DocumentExtractionError("No readable text was found in the DOCX file")

    return ExtractionResult(
        text=text,
        extraction_method="python_docx",
        item_count=len(parts),
    )


def _extract_xlsx(file_path: Path) -> ExtractionResult:
    try:
        workbook = load_workbook(filename=file_path, read_only=True, data_only=True)
    except Exception as error:
        raise DocumentExtractionError("The XLSX workbook could not be opened") from error

    lines: list[str] = []
    row_count = 0
    scanned_rows = 0
    warnings: list[str] = []

    try:
        for worksheet in workbook.worksheets:
            lines.append(f"--- Sheet: {worksheet.title} ---")
            for row in worksheet.iter_rows(max_col=MAX_COLUMNS, values_only=True):
                scanned_rows += 1
                if scanned_rows > MAX_TOTAL_ROWS:
                    warnings.append(
                        f"Extraction stopped after {MAX_TOTAL_ROWS} rows, including empty ones"
                    )
                    break
                if row_count >= MAX_SPREADSHEET_ROWS:
                    warnings.append(
                        f"Extraction stopped after {MAX_SPREADSHEET_ROWS} spreadsheet rows"
                    )
                    break
                values = ["" if value is None else str(value) for value in row]
                if any(value.strip() for value in values):
                    lines.append(" | ".join(values))
                    row_count += 1
            if row_count >= MAX_SPREADSHEET_ROWS or scanned_rows > MAX_TOTAL_ROWS:
                break
    finally:
        workbook.close()

    text = _clean_text(lines)
    if not text:
        raise DocumentExtractionError("No populated cells were found in the XLSX workbook")

    return ExtractionResult(
        text=text,
        extraction_method="openpyxl",
        item_count=row_count,
        warnings=warnings,
    )


def _extract_csv(file_path: Path) -> ExtractionResult:
    try:
        content = file_path.read_text(encoding="utf-8-sig")
        reader = csv.reader(io.StringIO(content))
        lines: list[str] = []
        for index, row in enumerate(reader):
            if index >= MAX_SPREADSHEET_ROWS:
                break
            if any(cell.strip() for cell in row):
                lines.append(" | ".join(cell.strip() for cell in row))
    except (OSError, UnicodeError, csv.Error) as error:
        raise DocumentExtractionError("The CSV file could not be parsed") from error

    text = _clean_text(lines)
    if not text:
        raise DocumentExtractionError("No rows were found in the CSV file")

    warnings = []
    if len(lines) >= MAX_SPREADSHEET_ROWS:
        warnings.append(f"Extraction stopped after {MAX_SPREADSHEET_ROWS} CSV rows")

    return ExtractionResult(
        text=text,
        extraction_method="python_csv",
        item_count=len(lines),
        warnings=warnings,
    )


def _extract_plain_text(file_path: Path, extension: str) -> ExtractionResult:
    try:
        text = file_path.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError) as error:
        raise DocumentExtractionError("The text file could not be decoded as UTF-8") from error

    if not text:
        raise DocumentExtractionError("The text file is empty")

    method = "markdown" if extension == ".md" else "plain_text"
    return ExtractionResult(
        text=text,
        extraction_method=method,
        item_count=max(1, len(text.splitlines())),
    )


def extract_document(file_path: Path, extension: str) -> ExtractionResult:
    """Dispatch one already-validated upload to its format-specific extractor."""
    normalized_extension = extension.lower()
    try:
        enforce_upload_limits(file_path, normalized_extension)
        return _dispatch(file_path, normalized_extension)
    except UploadLimitError as error:
        raise DocumentExtractionError(str(error)) from error


def _dispatch(file_path: Path, normalized_extension: str) -> ExtractionResult:
    if normalized_extension == ".pdf":
        return _extract_pdf(file_path)
    if normalized_extension in {".png", ".jpg", ".jpeg"}:
        return _extract_image(file_path)
    if normalized_extension == ".docx":
        return _extract_docx(file_path)
    if normalized_extension == ".xlsx":
        return _extract_xlsx(file_path)
    if normalized_extension == ".csv":
        return _extract_csv(file_path)
    if normalized_extension in {".txt", ".md"}:
        return _extract_plain_text(file_path, normalized_extension)

    raise DocumentExtractionError(f"No extractor exists for {normalized_extension}")
