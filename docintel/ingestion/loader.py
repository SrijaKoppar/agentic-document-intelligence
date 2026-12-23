"""
Turns a file into a NormalizedDocument.
"""
import os

from docintel.schemas import ExtractionError, ExtractionResult, NormalizedDocument
from docintel.identity import (
    DEFAULT_WORKSPACE,
    compute_content_hash,
    make_document_id,
)
from docintel.ingestion.spreadsheet import extract_spreadsheet
from docintel.ingestion.pdf import extract_pdf

_READERS = {
    "pdf": extract_pdf,
    "xlsx": extract_spreadsheet,
    "xls": extract_spreadsheet,
    "csv": extract_spreadsheet,
}


def build_document(file_path: str, extraction: ExtractionResult,
                   workspace_id: str = DEFAULT_WORKSPACE) -> NormalizedDocument:
    """Attach identity to extracted content. Section IDs become document-scoped."""
    content_hash = compute_content_hash(file_path)
    document_id = make_document_id(content_hash, workspace_id)
    return NormalizedDocument(
        document_id=document_id,
        workspace_id=workspace_id,
        filename=os.path.basename(file_path),
        file_type=os.path.splitext(file_path)[1].lstrip(".").lower(),
        content_hash=content_hash,
        sections=[
            s.model_copy(update={"section_id": f"{document_id}:{s.section_id}"})
            for s in extraction.sections
        ],
        warnings=extraction.warnings,
        metadata=extraction.metadata,
    )


def load_document(file_path: str,
                  workspace_id: str = DEFAULT_WORKSPACE) -> NormalizedDocument:
    """Extract and normalise a file. Raises ExtractionError on failure."""
    file_type = os.path.splitext(file_path)[1].lstrip(".").lower()
    reader = _READERS.get(file_type)
    if not reader:
        raise ExtractionError("unsupported_type", f"Unsupported file type: .{file_type}")
    return build_document(file_path, reader(file_path), workspace_id)


def save_document(document: NormalizedDocument, directory: str) -> str:
    """Write the normalised form next to the upload, for inspection and indexing."""
    path = os.path.join(directory, "normalized.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(document.model_dump_json(indent=2))
    return path
