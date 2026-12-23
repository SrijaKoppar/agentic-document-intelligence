import pytest

from docintel.schemas import ExtractionError
from docintel.ingestion import load_document


def test_tables_keep_sheet_header_and_cell_positions(workbook):
    doc = load_document(workbook)
    revenue, region, notes = doc.sections
    assert revenue.location.sheet_name == "Revenue"
    assert revenue.location.table_name == "Segment Revenue"
    assert revenue.location.cell_range == "A3:E5"
    assert (revenue.location.row_start, revenue.location.row_end) == (3, 5)
    assert revenue.metadata["header_row"] == 3
    assert [c["name"] for c in revenue.metadata["columns"]] == [
        "Segment", "2025", "2026", "Change", "Share"]
    assert "Row 4: Segment: Cloud | 2025: 120 | 2026: 145" in revenue.text
    assert "Share: 61.5%" in revenue.text
    assert region.location.cell_range == "A7:B8"
    assert notes.metadata["hidden"] is True
    assert "Code: 007" in notes.text
    assert doc.metadata["workbook_name"] == "book.xlsx"
    assert ("empty_sheet", "Blank") in [(w.code, w.sheet_name) for w in doc.warnings]


def test_formulas_without_saved_results_are_flagged(workbook):
    doc = load_document(workbook)
    cell = doc.sections[0].metadata["rows"][0]["cells"]["D"]
    assert cell == {"formula": "=C4-B4", "value": None}
    assert "=C4-B4 (not calculated)" in doc.sections[0].text
    assert "formula_not_calculated" in [w.code for w in doc.warnings]


def test_csv_preserves_strings_and_handles_latin1(tmp_path):
    path = tmp_path / "d.csv"
    path.write_bytes("item,code\ncaf\u00e9,007\n".encode("latin-1"))
    doc = load_document(str(path))
    assert "item: caf\u00e9 | code: 007" in doc.sections[0].text
    assert [w.code for w in doc.warnings] == ["encoding_fallback"]


def test_table_without_header(tmp_path):
    path = tmp_path / "d.csv"
    path.write_text("1,2\n3,4\n")
    doc = load_document(str(path))
    assert doc.sections[0].metadata["header_row"] is None
    assert "Row 1: Column A: 1 | Column B: 2" in doc.sections[0].text


def test_legacy_xls(tmp_path):
    xlwt = pytest.importorskip("xlwt")
    book = xlwt.Workbook()
    sheet = book.add_sheet("Old")
    for c, (head, value) in enumerate([("Name", "pen"), ("Qty", 3)]):
        sheet.write(0, c, head)
        sheet.write(1, c, value)
    path = tmp_path / "old.xls"
    book.save(str(path))
    assert "Row 2: Name: pen | Qty: 3" in load_document(str(path)).sections[0].text


@pytest.mark.parametrize("name, content, code", [
    ("x.csv", b"", "empty_file"),
    ("x.csv", b"\n\n", "no_content"),
    ("x.csv", b"a,b\x00\x00", "malformed_file"),
    ("x.xlsx", b"not a workbook", "malformed_file"),
    ("x.docx", b"abc", "unsupported_type"),
])
def test_bad_files(tmp_path, name, content, code):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(ExtractionError) as error:
        load_document(str(path))
    assert error.value.code == code
