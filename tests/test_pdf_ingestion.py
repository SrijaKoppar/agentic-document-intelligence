import pytest

from docintel.schemas import ExtractionError
from docintel.ingestion import load_document
from docintel.ingestion import pdf as module


def codes(document):
    return [(w.code, w.page_number) for w in document.warnings]


def test_pages_numbers_and_bookmark_headings(make_pdf):
    path = make_pdf("a.pdf", ["Intro text", "More intro", "Results text"],
                    bookmarks=[("Introduction", 0), ("Results", 2)])
    doc = load_document(path)
    assert [s.location.page_number for s in doc.sections] == [1, 2, 3]
    assert [s.heading for s in doc.sections] == ["Introduction", "Introduction", "Results"]
    assert "Results text" in doc.sections[2].text
    assert doc.sections[0].section_id == f"{doc.document_id}:p1"
    assert doc.metadata["total_pages"] == 3


def test_blank_page_is_reported_and_numbering_is_kept(make_pdf):
    doc = load_document(make_pdf("a.pdf", ["one", "", "three"]))
    assert [s.location.page_number for s in doc.sections] == [1, 3]
    assert codes(doc) == [("empty_page", 2)]


@pytest.mark.parametrize("content, code", [
    (b"", "empty_file"),
    (b"this is not a pdf", "malformed_file"),
])
def test_unreadable_files(tmp_path, content, code):
    path = tmp_path / "x.pdf"
    path.write_bytes(content)
    with pytest.raises(ExtractionError) as error:
        load_document(str(path))
    assert error.value.code == code


def test_password_protected(make_pdf):
    with pytest.raises(ExtractionError) as error:
        load_document(make_pdf("a.pdf", ["secret"], password="pw"))
    assert error.value.code == "encrypted"


def test_no_text_fails_explicitly(make_pdf, monkeypatch):
    monkeypatch.setattr(module, "ocr_pages", lambda path: ({}, "OCR found no text."))
    path = make_pdf("a.pdf", [""])
    with pytest.raises(ExtractionError) as error:
        load_document(path)
    assert error.value.code == "no_extractable_text"



def test_ocr_fallback_keeps_page_numbers(make_pdf, monkeypatch):
    monkeypatch.setattr(module, "ocr_pages", lambda path: ({2: "scanned"}, ""))
    doc = load_document(make_pdf("a.pdf", ["", ""]))
    assert [(s.location.page_number, s.text) for s in doc.sections] == [(2, "scanned")]
    assert codes(doc) == [("ocr_used", None), ("empty_page", 1)]
