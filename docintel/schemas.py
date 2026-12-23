"""
Format-independent representation of an extracted document.

Everything downstream (chunking, indexing, citations) reads these models,
never a PDF- or Excel-specific structure.
"""
from typing import Any

from pydantic import BaseModel, Field

# Bump whenever extraction output changes, so stale indexes can be rebuilt.
EXTRACTION_VERSION = "1"


class SourceLocation(BaseModel):
    page_number: int | None = None
    sheet_name: str | None = None
    section_heading: str | None = None
    table_name: str | None = None
    row_start: int | None = None  # 1-based, as shown in the spreadsheet
    row_end: int | None = None
    cell_range: str | None = None  # e.g. "A3:D5"


class DocumentSection(BaseModel):
    section_id: str
    text: str
    heading: str | None = None
    location: SourceLocation = Field(default_factory=SourceLocation)
    content_type: str = "text"  # "text" | "table"
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExtractionWarning(BaseModel):
    """A non-fatal problem: the document was extracted, but not perfectly."""
    code: str
    message: str
    page_number: int | None = None
    sheet_name: str | None = None


class ExtractionError(Exception):
    """A fatal problem: no usable content could be extracted."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ExtractionResult(BaseModel):
    """What a reader returns, before a document identity is attached."""
    sections: list[DocumentSection]
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class NormalizedDocument(BaseModel):
    document_id: str
    workspace_id: str
    filename: str
    file_type: str
    content_hash: str
    extraction_version: str = EXTRACTION_VERSION
    sections: list[DocumentSection]
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
