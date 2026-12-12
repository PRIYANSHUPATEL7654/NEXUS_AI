"""Upload limits use real generated files; only OCR itself is replaced."""

import asyncio
import io
import struct
import tempfile
import unittest
import warnings
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi import HTTPException, Response, UploadFile
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from sqlalchemy import func, select
from starlette.datastructures import Headers

from app.models import StoredFile
from app.routers.files import upload_file
from app.services import document_extraction
from app.services.document_extraction import DocumentExtractionError, extract_document
from app.services.money_file_parser import parse_money_file
from app.services.upload_limits import UploadLimitError, enforce_upload_limits
from tests.database_case import DatabaseTestCase


MEGABYTE = 1024 * 1024


def pdf_bytes(pages: int, size: float = 200) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(size, size)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def pdf_with_image(width: int, height: int) -> bytes:
    """A normal-sized page whose embedded one-bit image declares the given size."""
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    image = DecodedStreamObject()
    image.set_data(b"\x00" * ((width + 7) // 8 * height))
    image.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(width), NameObject("/Height"): NumberObject(height),
        NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(1),
    })
    content = DecodedStreamObject()
    content.set_data(b"q 200 0 0 200 0 0 cm /Im0 Do Q")
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): writer._add_object(image.flate_encode())}),
    })
    page[NameObject("/Contents")] = writer._add_object(content)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def png_header(width: int, height: int) -> bytes:
    """A tiny PNG that only claims its dimensions, as a decompression bomb does."""
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    header = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\x00")) + chunk(b"IEND", b"")


def office_bytes(extension: str, expanded_megabytes: int) -> bytes:
    member = "xl/workbook.xml" if extension == ".xlsx" else "word/document.xml"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, b"<x/>")
        for index in range(expanded_megabytes):
            archive.writestr(f"padding{index}.xml", b"0" * MEGABYTE)
    return output.getvalue()


class UploadLimitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        catcher = warnings.catch_warnings()
        catcher.__enter__()
        self.addCleanup(catcher.__exit__, None, None, None)
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)

    def write(self, content: bytes, extension: str) -> Path:
        path = self.directory / f"sample{extension}"
        path.write_bytes(content)
        return path

    def test_uncompressed_size(self):
        for extension in (".docx", ".xlsx"):
            with self.subTest(extension=extension):
                enforce_upload_limits(self.write(office_bytes(extension, 99), extension), extension)
                bomb = self.write(office_bytes(extension, 101), extension)
                self.assertLess(bomb.stat().st_size, MEGABYTE)
                with self.assertRaisesRegex(UploadLimitError, "100 MB"):
                    enforce_upload_limits(bomb, extension)

    def test_understated_archive_sizes_cannot_expand_past_the_declared_size(self):
        content = office_bytes(".docx", 1)
        forged = content.replace(struct.pack("<I", MEGABYTE), struct.pack("<I", 10))
        self.assertNotEqual(content, forged)
        with zipfile.ZipFile(io.BytesIO(forged)) as archive, archive.open("padding0.xml") as member:
            with self.assertRaises(zipfile.BadZipFile):
                member.read()

    def test_pdf_page_count(self):
        enforce_upload_limits(self.write(pdf_bytes(300), ".pdf"), ".pdf")
        with self.assertRaisesRegex(UploadLimitError, "301 pages"):
            enforce_upload_limits(self.write(pdf_bytes(301), ".pdf"), ".pdf")

    def test_image_pixels(self):
        enforce_upload_limits(self.write(png_header(8000, 5000), ".png"), ".png")
        # The second size is past Pillow's own limit, which raises a different error.
        for size in ((8001, 5000), (50_000, 50_000)):
            with self.subTest(size=size), self.assertRaisesRegex(UploadLimitError, "40 megapixels"):
                enforce_upload_limits(self.write(png_header(*size), ".png"), ".png")

    def test_ocr_page_count_is_checked_before_any_ocr(self):
        with patch.object(document_extraction, "_ocr_image", return_value="Scanned text") as ocr:
            result = extract_document(self.write(pdf_bytes(50), ".pdf"), ".pdf")
            self.assertEqual((ocr.call_count, result.page_count), (50, 50))
            ocr.reset_mock()
            with self.assertRaisesRegex(DocumentExtractionError, "51 scanned pages"):
                extract_document(self.write(pdf_bytes(51), ".pdf"), ".pdf")
            ocr.assert_not_called()

    def test_scanned_pages_obey_the_pixel_limit(self):
        samples = {
            "allowed": (pdf_with_image(8000, 5000), True),
            "huge page": (pdf_bytes(1, size=3200), False),
            "huge embedded image": (pdf_with_image(8000, 5001), False),
        }
        for name, (content, allowed) in samples.items():
            with self.subTest(name=name), patch.object(document_extraction, "_ocr_image", return_value="Scanned text") as ocr:
                path = self.write(content, ".pdf")
                if allowed:
                    extract_document(path, ".pdf")
                    ocr.assert_called_once()
                else:
                    with self.assertRaisesRegex(DocumentExtractionError, "40 megapixels"):
                        extract_document(path, ".pdf")
                    ocr.assert_not_called()

    def test_files_stored_before_the_limits_are_checked_when_read(self):
        with self.assertRaisesRegex(DocumentExtractionError, "300"):
            extract_document(self.write(pdf_bytes(301), ".pdf"), ".pdf")
        with self.assertRaisesRegex(ValueError, "100 MB"):
            parse_money_file(self.write(office_bytes(".xlsx", 101), ".xlsx"), ".xlsx")

    def test_ordinary_documents_still_work(self):
        document = Document()
        document.add_paragraph("An ordinary synthetic document")
        path = self.directory / "ordinary.docx"
        document.save(path)
        self.assertIn("ordinary synthetic", extract_document(path, ".docx").text)


class UploadLimitEndpointTests(DatabaseTestCase):
    def test_rejected_upload_leaves_no_file_or_record(self):
        samples = {
            "bomb.docx": office_bytes(".docx", 101),
            "pages.pdf": pdf_bytes(301),
            "pixels.png": png_header(8001, 5000),
        }
        for name, content in samples.items():
            with self.subTest(name=name):
                upload = UploadFile(
                    io.BytesIO(content), filename=name,
                    headers=Headers({"content-type": "application/octet-stream"}),
                )
                with self.assertRaises(HTTPException) as context:
                    asyncio.run(upload_file(upload, Response(), db=self.db, current_user=self.user))
                self.assertEqual(context.exception.status_code, 422)
        self.assertEqual([path for path in self.upload_root.rglob("*") if path.is_file()], [])
        self.assertEqual(self.db.scalar(select(func.count(StoredFile.id))), 0)


if __name__ == "__main__":
    unittest.main()
