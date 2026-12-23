"""
Content-based document identity and duplicate detection.
"""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone

DEFAULT_WORKSPACE = "default"
_lock = threading.Lock()


def compute_content_hash(file_path: str) -> str:
    """SHA-256 of the file bytes, read in blocks."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def make_document_id(content_hash: str, workspace_id: str = DEFAULT_WORKSPACE) -> str:
    """Deterministic ID: same bytes in the same workspace give the same ID."""
    key = f"{workspace_id}\0{content_hash}".encode("utf-8")
    return "doc_" + hashlib.sha256(key).hexdigest()[:32]


def safe_filename(filename: str) -> str:
    """Strip directories and control characters from a client-supplied name."""
    name = os.path.basename((filename or "").replace("\\", "/"))
    name = "".join(c for c in name if c.isprintable()).strip().lstrip(".")
    stem, ext = os.path.splitext(name)
    return (stem[:150] + ext[:20]) or "upload"


class DocumentRegistry:
    """
    Small JSON-file registry of uploaded documents.

    Safe across threads in one process; not across multiple server processes.
    """

    def __init__(self, path: str):
        self.path = path

    def _load(self) -> dict:
        if not os.path.exists(self.path):
            return {}
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def all(self) -> dict:
        """Every registered document, keyed by document ID."""
        with _lock:
            return self._load()

    def register(self, content_hash: str, filename: str,
                 workspace_id: str = DEFAULT_WORKSPACE) -> dict:
        """
        Record an upload. The returned "upload_status" is one of:
          new                   - content not seen before
          duplicate             - identical content already registered
          same_name_new_content - new content under an already-used filename
                                  (possibly an updated version); the older
                                  document IDs are listed in "previous_ids"
        """
        document_id = make_document_id(content_hash, workspace_id)
        with _lock:
            records = self._load()
            previous_ids = [
                doc_id for doc_id, r in records.items()
                if r["workspace_id"] == workspace_id
                and filename in r["filenames"]
                and doc_id != document_id
            ]
            record = records.get(document_id)
            if record:
                status = "duplicate"
                if filename not in record["filenames"]:
                    record["filenames"].append(filename)
            else:
                status = "same_name_new_content" if previous_ids else "new"
                records[document_id] = {
                    "workspace_id": workspace_id,
                    "content_hash": content_hash,
                    "filenames": [filename],
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                }

            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(records, f, indent=2)
            os.replace(tmp, self.path)

        return {
            "document_id": document_id,
            "upload_status": status,
            "previous_ids": previous_ids,
        }
