"""Settings, read from environment variables."""
import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
SUPPORTED_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv"}
