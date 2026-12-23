"""Fixtures are generated at test time, so no documents are committed."""
import openpyxl
import pytest


def build_pdf(path, pages, bookmarks=None, password=None):
    """Write a minimal PDF. Each item is page text ("" for a blank page)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for text in pages:
        writer.add_blank_page(612, 792)
        page = writer.pages[-1]
        if text:
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    for title, page_index in (bookmarks or []):
        writer.add_outline_item(title=title, page_number=page_index)
    if password:
        writer.encrypt(password)
    with open(path, "wb") as f:
        writer.write(f)
    return str(path)


@pytest.fixture
def make_pdf(tmp_path):
    def make(name, pages, **kwargs):
        return build_pdf(tmp_path / name, pages, **kwargs)
    return make


@pytest.fixture
def workbook(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Revenue"
    ws.append(["Segment Revenue"])
    ws.append([])
    ws.append(["Segment", 2025, 2026, "Change", "Share"])
    ws.append(["Cloud", 120, 145, "=C4-B4", 0.615])
    ws.append(["Consulting", 80, 91, "=C5-B5", 0.385])
    ws["E4"].number_format = ws["E5"].number_format = "0.0%"
    ws.append([])
    ws.append(["Region", "Head"])
    ws.append(["APAC", "Rao"])
    hidden = wb.create_sheet("Notes")
    hidden.sheet_state = "hidden"
    hidden.append(["Code", "Note"])
    hidden.append(["007", "keep zeros"])
    wb.create_sheet("Blank")
    path = tmp_path / "book.xlsx"
    wb.save(path)
    return str(path)
