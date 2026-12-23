"""
Optional OCR. Needs the pytesseract and pdf2image packages, plus the
Tesseract and Poppler programs.
"""


def ocr_pages(path: str) -> tuple[dict[int, str], str]:
    """Return ({page_number: text}, reason_nothing_was_found)."""
    try:
        import pytesseract
        from pdf2image import convert_from_path, pdfinfo_from_path
    except ImportError:
        return {}, "OCR is not installed."

    found = {}
    try:
        # One page at a time, so a long scan does not fill memory.
        for number in range(1, pdfinfo_from_path(path)["Pages"] + 1):
            [image] = convert_from_path(path, dpi=200,
                                        first_page=number, last_page=number)
            if text := pytesseract.image_to_string(image).strip():
                found[number] = text
    except Exception as error:
        return {}, f"OCR failed: {error}"
    return found, "" if found else "OCR found no text."
