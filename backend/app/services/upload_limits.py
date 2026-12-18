"""Limits that stop a small upload from expanding into a very large workload.

They are checked when a file is uploaded and again before it is read, because
files stored by an earlier version never passed the upload check.
"""

import zipfile
from pathlib import Path

from PIL import Image
from pypdf import PdfReader


MAX_UNCOMPRESSED_MB = 100
MAX_UNCOMPRESSED_BYTES = MAX_UNCOMPRESSED_MB * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_OCR_PAGES = 50
MAX_IMAGE_MEGAPIXELS = 40
MAX_IMAGE_PIXELS = MAX_IMAGE_MEGAPIXELS * 1_000_000

ARCHIVE_EXTENSIONS = {".docx", ".xlsx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


class UploadLimitError(ValueError):
    """Raised when a file is valid but too expensive to process."""


def check_uncompressed_size(file_path: Path) -> None:
    # zipfile never returns more than the size an entry declares, so a file that
    # understates its sizes is cut short instead of exceeding this total.
    with zipfile.ZipFile(file_path) as archive:
        total = sum(entry.file_size for entry in archive.infolist())
    if total > MAX_UNCOMPRESSED_BYTES:
        raise UploadLimitError(
            f"This file expands to more than {MAX_UNCOMPRESSED_MB} MB when opened"
        )


def check_pdf_pages(page_count: int) -> None:
    if page_count > MAX_PDF_PAGES:
        raise UploadLimitError(
            f"This PDF has {page_count} pages. The maximum is {MAX_PDF_PAGES}"
        )


def check_ocr_pages(page_count: int) -> None:
    if page_count > MAX_OCR_PAGES:
        raise UploadLimitError(
            f"This PDF has {page_count} scanned pages that need OCR. "
            f"The maximum is {MAX_OCR_PAGES}"
        )


def check_image_pixels(width: float, height: float) -> None:
    if width * height > MAX_IMAGE_PIXELS:
        raise UploadLimitError(
            f"This file contains an image larger than {MAX_IMAGE_MEGAPIXELS} megapixels"
        )


def enforce_upload_limits(file_path: Path, extension: str) -> None:
    """Check the limits that can be read without fully decoding the file.

    Unreadable files pass, because extraction reports those with its own message.
    """
    try:
        if extension in ARCHIVE_EXTENSIONS:
            check_uncompressed_size(file_path)
        elif extension in IMAGE_EXTENSIONS:
            # Image.open reads only the header; pixels are decoded later.
            with Image.open(file_path) as image:
                check_image_pixels(*image.size)
        elif extension == ".pdf":
            with PdfReader(file_path) as reader:
                check_pdf_pages(len(reader.pages))
    except UploadLimitError:
        raise
    except Image.DecompressionBombError as error:
        raise UploadLimitError(
            f"This file contains an image larger than {MAX_IMAGE_MEGAPIXELS} megapixels"
        ) from error
    except Exception:
        return
