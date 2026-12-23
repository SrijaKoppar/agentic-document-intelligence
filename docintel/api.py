"""HTTP API: upload documents and inspect what was extracted."""
import os
import re
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile

from docintel import config
from docintel.identity import DocumentRegistry, compute_content_hash, safe_filename
from docintel.ingestion import load_document
from docintel.ingestion.loader import save_document
from docintel.schemas import ExtractionError, NormalizedDocument

app = FastAPI(title="Agentic Document Intelligence")

_DOCUMENT_ID = re.compile(r"doc_[0-9a-f]{32}")


def _registry() -> DocumentRegistry:
    return DocumentRegistry(str(config.DATA_DIR / "registry.json"))


def _receive(file: UploadFile, target: str) -> None:
    """Copy the upload to disk, stopping at the size limit."""
    size = 0
    with open(target, "wb") as out:
        while block := file.file.read(1024 * 1024):
            size += len(block)
            if size > config.MAX_UPLOAD_BYTES:
                raise HTTPException(413, "The file is too large.")
            out.write(block)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/documents", status_code=201)
def upload_document(file: UploadFile):
    stem, extension = os.path.splitext(safe_filename(file.filename))
    extension = extension.lower()
    if extension not in config.SUPPORTED_EXTENSIONS:
        raise HTTPException(415, f"Unsupported file type: {extension or 'none'}")

    uploads = config.DATA_DIR / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=uploads) as staging:
        staged = os.path.join(staging, stem + extension)
        _receive(file, staged)
        identity = _registry().register(compute_content_hash(staged), stem + extension)
        directory = uploads / identity["document_id"]
        directory.mkdir(exist_ok=True)
        path = directory / (stem + extension)
        os.replace(staged, path)

    try:
        document = load_document(str(path))
    except ExtractionError as error:
        raise HTTPException(422, {"code": error.code, "message": error.message,
                                  "document_id": identity["document_id"]})
    save_document(document, str(directory))

    return {
        **identity,
        "filename": document.filename,
        "section_count": len(document.sections),
        "warnings": [w.model_dump(exclude_none=True) for w in document.warnings],
    }


@app.get("/documents")
def list_documents():
    return [{"document_id": key, **record} for key, record in _registry().all().items()]


@app.get("/documents/{document_id}")
def get_document(document_id: str) -> NormalizedDocument:
    if _DOCUMENT_ID.fullmatch(document_id):
        saved = Path(config.DATA_DIR, "uploads", document_id, "normalized.json")
        if saved.exists():
            return NormalizedDocument.model_validate_json(saved.read_text("utf-8"))
    raise HTTPException(404, "Document not found.")
