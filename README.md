# Agentic Document Intelligence

Ask questions about your documents and get answers with sources. It is being
built in phases; only the first is complete.

## Working now

- PDF extraction by page, with bookmark headings and optional OCR
- Excel and CSV extraction by table, with sheet and cell positions and formulas
- Content-based document IDs and duplicate detection
- An API to upload documents and inspect the extracted content

## Planned

Structure-aware chunking, embeddings and a vector store, hybrid retrieval,
grounded answers with citations, agent skills and evaluation.

## Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest
uvicorn docintel.api:app --reload
```

Then open http://127.0.0.1:8000/docs to try the API.

For scanned PDFs, install `requirements-ocr.txt`, Tesseract and Poppler.

The API has no authentication, so run it only on your own machine.
