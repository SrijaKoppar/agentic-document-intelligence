"""
Excel and CSV extraction: one section per detected table, keeping sheet names,
header rows, cell positions and formulas.
"""
import csv
import datetime as dt
import os

import openpyxl
from openpyxl.utils import get_column_letter

from docintel.schemas import (
    DocumentSection,
    ExtractionError,
    ExtractionResult,
    ExtractionWarning,
    SourceLocation,
)


# ── Loading: every format becomes {(row, column): cell} per sheet ──────────

def _plain(value):
    """Make a cell value JSON-safe."""
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    return value


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _load_xlsx(file_path, warnings):
    # openpyxl gives either formulas or cached values, so read the file twice.
    values_wb = openpyxl.load_workbook(file_path, data_only=True)
    formulas_wb = openpyxl.load_workbook(file_path, data_only=False)

    for ws in values_wb.worksheets:
        cells, uncalculated = {}, 0
        for row in formulas_wb[ws.title].iter_rows():
            for source in row:
                raw = source.value
                if _is_blank(raw):
                    continue
                cell = {}
                if source.data_type == "f":
                    cell["formula"] = str(getattr(raw, "text", raw))
                    value = ws.cell(source.row, source.column).value
                    if value is None:
                        uncalculated += 1
                else:
                    value = raw
                cell["value"] = _plain(value)
                if source.number_format != "General":
                    cell["number_format"] = source.number_format
                cells[(source.row, source.column)] = cell

        if uncalculated:
            warnings.append(ExtractionWarning(
                code="formula_not_calculated", sheet_name=ws.title,
                message=f"{uncalculated} formula cell(s) have no saved result; "
                        "only the formula is available."))
        merged = [str(r) for r in ws.merged_cells.ranges]
        if merged:
            warnings.append(ExtractionWarning(
                code="merged_cells", sheet_name=ws.title,
                message="Merged cells keep their value in the top-left cell only."))
        yield ws.title, cells, {"hidden": ws.sheet_state != "visible",
                                "merged_ranges": merged}


def _load_xls(file_path, warnings):
    import xlrd

    book = xlrd.open_workbook(file_path)
    for sheet in book.sheets():
        cells = {}
        for r in range(sheet.nrows):
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                value = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    value = xlrd.xldate_as_datetime(value, book.datemode)
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = bool(value)
                elif cell.ctype == xlrd.XL_CELL_NUMBER and value.is_integer():
                    value = int(value)
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    value = xlrd.error_text_from_code.get(value, "#ERROR")
                if not _is_blank(value):
                    cells[(r + 1, c + 1)] = {"value": _plain(value)}
        yield sheet.name, cells, {"hidden": sheet.visibility != 0}


def csv_encoding(file_path: str) -> str:
    """UTF-8 (with or without BOM), otherwise Latin-1."""
    try:
        with open(file_path, encoding="utf-8-sig") as f:
            while f.read(1024 * 1024):
                pass
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "latin-1"


def _load_csv(file_path, warnings):
    encoding = csv_encoding(file_path)
    if encoding == "latin-1":
        warnings.append(ExtractionWarning(
            code="encoding_fallback",
            message="File is not UTF-8; read as Latin-1. Check special characters."))
    with open(file_path, encoding=encoding, newline="") as f:
        content = f.read()
    if "\0" in content:
        raise ExtractionError("malformed_file", "The CSV contains binary data.")
    # Values stay as strings, so codes like "007" are preserved exactly.
    cells = {
        (r, c): {"value": value}
        for r, row in enumerate(csv.reader(content.splitlines(keepends=True),
                                           strict=True), start=1)
        for c, value in enumerate(row, start=1) if not _is_blank(value)
    }
    yield "Sheet1", cells, {"hidden": False}


# ── Table detection ──────────────────────────────────────────

def _display(cell) -> str:
    value = cell["value"]
    if value is None:
        return f"{cell.get('formula', '')} (not calculated)"
    fmt = cell.get("number_format", "")
    if "%" in fmt and isinstance(value, (int, float)):
        decimals = len(fmt.split("%")[0].partition(".")[2])
        return f"{value * 100:.{decimals}f}%"
    text = str(value)
    if text.endswith("T00:00:00"):
        text = text[:-9]
    return " ".join(text.split())


def _is_label(cell) -> bool:
    """Could this cell be a column header? Text, a year or a date."""
    value = cell["value"]
    if "formula" in cell:
        return False
    if isinstance(value, int) and not isinstance(value, bool):
        return 1900 <= value <= 2100
    if isinstance(value, str):
        try:
            float(value.replace(",", ""))
        except ValueError:
            return True
        return value.isdigit() and 1900 <= int(value) <= 2100
    return False


def _looks_like_header(row: dict, width: int) -> bool:
    return (
        len(row) >= max(1, (width + 1) // 2)
        and all(_is_label(c) for c in row.values())
        and any(isinstance(c["value"], str) and not c["value"].isdigit()
                for c in row.values())
    )


def _blocks(cells):
    """Group cells into blocks of consecutive non-empty rows."""
    rows = {}
    for (r, c), cell in cells.items():
        rows.setdefault(r, {})[c] = cell
    block = []
    for r in sorted(rows):
        if block and r != block[-1][0] + 1:
            yield block
            block = []
        block.append((r, rows[r]))
    if block:
        yield block


def _sheet_sections(sheet_index, sheet_name, cells, sheet_meta, warnings):
    sections, title = [], None
    blocks = list(_blocks(cells))

    for position, block in enumerate(blocks):
        # A lone cell before another block is that table's title.
        if len(block) == 1 and len(block[0][1]) == 1 and position + 1 < len(blocks):
            title = _display(next(iter(block[0][1].values())))
            continue

        columns = sorted({c for _, row in block for c in row})
        # Leading single-cell rows above a wider table are also title text.
        titles = []
        while len(columns) > 1 and len(block) > 1 and len(block[0][1]) == 1:
            titles.append(_display(next(iter(block[0][1].values()))))
            block = block[1:]
            columns = sorted({c for _, row in block for c in row})
        name = " - ".join(([title] if title else []) + titles) or None
        title = None

        header_row = None
        if len(block) > 1 and _looks_like_header(block[0][1], len(columns)):
            header_row, header = block[0]
            data = block[1:]
        else:
            header, data = {}, block
            if len(block) > 1:
                warnings.append(ExtractionWarning(
                    code="header_not_detected", sheet_name=sheet_name,
                    message=f"No header row found for the table at row {block[0][0]}; "
                            "column letters are used."))

        labels = {}
        for c in columns:
            letter = get_column_letter(c)
            label = _display(header[c]) if c in header else f"Column {letter}"
            if label in labels.values():
                label = f"{label} ({letter})"
            labels[c] = label

        cell_range = (f"{get_column_letter(columns[0])}{block[0][0]}:"
                      f"{get_column_letter(columns[-1])}{block[-1][0]}")
        lines = [f"Sheet: {sheet_name}"]
        if name:
            lines.append(f"Table: {name}")
        lines.append("Columns: " + " | ".join(labels.values()))
        for r, row in data:
            lines.append(f"Row {r}: " + " | ".join(
                f"{labels[c]}: {_display(row[c])}" for c in columns if c in row))

        sections.append(DocumentSection(
            section_id=f"s{sheet_index}:r{block[0][0]}",
            text="\n".join(lines),
            heading=name,
            content_type="table",
            location=SourceLocation(
                sheet_name=sheet_name, table_name=name,
                row_start=block[0][0], row_end=block[-1][0], cell_range=cell_range),
            metadata={
                **sheet_meta,
                "header_row": header_row,
                "columns": [{"letter": get_column_letter(c), "name": labels[c]}
                            for c in columns],
                "rows": [{"row_number": r,
                          "cells": {get_column_letter(c): row[c] for c in sorted(row)}}
                         for r, row in data],
            },
        ))
    return sections


def extract_spreadsheet(file_path: str) -> ExtractionResult:
    """Extract a workbook or CSV into one section per table."""
    if os.path.getsize(file_path) == 0:
        raise ExtractionError("empty_file", "The file is empty.")

    ext = os.path.splitext(file_path)[1].lower()
    loader = {".xlsx": _load_xlsx, ".xls": _load_xls, ".csv": _load_csv}.get(ext)
    if not loader:
        raise ExtractionError("unsupported_type", f"Unsupported file type: {ext}")

    warnings, sections, sheets = [], [], []
    try:
        for index, (name, cells, meta) in enumerate(loader(file_path, warnings), start=1):
            used_range = None
            if cells:
                rows = [r for r, _ in cells]
                cols = [c for _, c in cells]
                used_range = (f"{get_column_letter(min(cols))}{min(rows)}:"
                              f"{get_column_letter(max(cols))}{max(rows)}")
                sections += _sheet_sections(index, name, cells, meta, warnings)
            else:
                warnings.append(ExtractionWarning(
                    code="empty_sheet", sheet_name=name,
                    message=f"Sheet '{name}' is empty."))
            sheets.append({"sheet_name": name, "used_range": used_range,
                           "hidden": meta["hidden"]})
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError("malformed_file", f"Could not read the spreadsheet: {e}")

    if not sections:
        raise ExtractionError("no_content", "The spreadsheet has no data.")

    workbook = os.path.basename(file_path)
    return ExtractionResult(
        sections=sections, warnings=warnings,
        metadata={"workbook_name": workbook, "sheets": sheets},
    )
