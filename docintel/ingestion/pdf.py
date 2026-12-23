"""
PDF extraction: one section per page, keeping page numbers and bookmark
headings. Uses OCR only when the whole document has no text layer.
"""
import os

from pypdf import PdfReader
from pypdf.generic import DictionaryObject

from docintel.ingestion.ocr import ocr_pages
from docintel.schemas import (
    DocumentSection,
    ExtractionError,
    ExtractionResult,
    ExtractionWarning,
    SourceLocation,
)


def _outline_headings(reader) -> dict:
    """Map page index -> bookmark titles. PDFs without bookmarks give {}."""
    headings = {}

    def walk(items):
        for item in items:
            if isinstance(item, list):
                walk(item)
                continue
            try:
                index = reader.get_destination_page_number(item)
            except Exception:
                continue  # broken bookmark
            if index >= 0 and item.title:
                headings.setdefault(index, []).append(str(item.title).strip())

    try:
        walk(reader.outline)
    except Exception:
        return {}
    return headings


def _has_image(resources, depth=0) -> bool:
    """True if the page resources reference an image (possibly inside a form)."""
    try:
        xobjects = resources.get_object().get("/XObject")
        if not xobjects:
            return False
        for ref in xobjects.get_object().values():
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Image":
                return True
            if depth < 2 and "/Resources" in obj and _has_image(obj["/Resources"], depth + 1):
                return True
    except Exception:
        return False
    return False


def extract_pdf(file_path: str) -> ExtractionResult:
    """Extract a PDF into one section per non-empty page."""
    if os.path.getsize(file_path) == 0:
        raise ExtractionError("empty_file", "The file is empty.")

    try:
        reader = PdfReader(file_path)
        encrypted = reader.is_encrypted
        unlocked = not encrypted or bool(reader.decrypt(""))
        total_pages = len(reader.pages) if unlocked else 0
    except Exception as e:
        if "PyCryptodome" in str(e):
            raise ExtractionError("encrypted", "The PDF uses unsupported encryption.")
        raise ExtractionError("malformed_file", f"Could not read the PDF: {e}")

    if not unlocked:
        raise ExtractionError("encrypted", "The PDF is password-protected.")
    if total_pages == 0:
        raise ExtractionError("no_extractable_text", "The PDF has no pages.")

    headings = _outline_headings(reader)
    warnings, texts, image_only, empty = [], {}, [], []

    for index, page in enumerate(reader.pages):
        number = index + 1
        try:
            text = (page.extract_text() or "").strip()
        except Exception as e:
            warnings.append(ExtractionWarning(
                code="page_extraction_failed", page_number=number,
                message=f"Page {number} could not be read: {e}"))
            continue
        if text:
            texts[number] = text
        elif _has_image(page.get("/Resources", DictionaryObject())):
            image_only.append(number)
        else:
            empty.append(number)

    method = "text"
    if not texts:
        texts, problem = ocr_pages(file_path)
        if not texts:
            raise ExtractionError(
                "no_extractable_text",
                "No text could be extracted; the PDF may be scanned or blank. " + problem)
        method = "ocr"
        warnings.append(ExtractionWarning(
            code="ocr_used",
            message="Text was recovered with OCR and may contain recognition errors."))
        image_only = [n for n in image_only if n not in texts]
        empty = [n for n in empty if n not in texts]

    for number in image_only:
        warnings.append(ExtractionWarning(
            code="image_only_page", page_number=number,
            message=f"Page {number} is an image with no text; its content is missing."))
    for number in empty:
        warnings.append(ExtractionWarning(
            code="empty_page", page_number=number,
            message=f"Page {number} has no extractable text."))

    sections, heading = [], None
    for index in range(total_pages):
        number = index + 1
        on_page = headings.get(index, [])
        if on_page:
            heading = on_page[0]
        if number in texts:
            sections.append(DocumentSection(
                section_id=f"p{number}",
                text=texts[number],
                heading=heading,
                location=SourceLocation(page_number=number, section_heading=heading),
                metadata={"extraction_method": method, "headings_on_page": on_page},
            ))
        if on_page:
            heading = on_page[-1]  # carries over to following pages

    return ExtractionResult(
        sections=sections,
        warnings=warnings,
        metadata={"total_pages": total_pages, "extraction_method": method},
    )
