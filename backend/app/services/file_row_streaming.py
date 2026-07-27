"""Low-level row streaming for Storage-backed .csv/.xlsx uploads.

Shared by every import pipeline (inventory upload, GRN upload). Deliberately
knows nothing about mappings, canonical fields, or domain validation — it only
turns raw file bytes into a lazy stream of string cells.

Both readers are lazy: the file is never materialised as a list of parsed rows.
Callers pull rows one at a time and keep only bounded state.

Not tied to a database table, so it sits outside the `app_nwms_<table>_service.py`
naming convention, like `storage_service.py`.
"""

import csv
import io
from collections.abc import Iterator

from openpyxl import load_workbook

CSV_SUFFIX = ".csv"
XLSX_SUFFIX = ".xlsx"
CONTENT_TYPES = {
    CSV_SUFFIX: "text/csv",
    XLSX_SUFFIX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class UnsupportedFileTypeError(Exception):
    pass


class EmptyFileError(Exception):
    pass


def iter_csv_rows(raw: bytes) -> Iterator[list[str]]:
    buffer = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="")
    for row in csv.reader(buffer):
        yield [(cell or "").strip() for cell in row]


def iter_xlsx_rows(raw: bytes) -> Iterator[list[str]]:
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        worksheet = workbook.active
        if worksheet is None:
            return
        for row in worksheet.iter_rows(values_only=True):
            yield ["" if cell is None else str(cell).strip() for cell in row]
    finally:
        workbook.close()


def iter_rows(raw: bytes, filename: str) -> Iterator[list[str]]:
    if filename.lower().endswith(CSV_SUFFIX):
        yield from iter_csv_rows(raw)
    elif filename.lower().endswith(XLSX_SUFFIX):
        yield from iter_xlsx_rows(raw)
    else:
        raise UnsupportedFileTypeError(f"Unsupported file type: {filename}")


def open_rows(raw: bytes, filename: str) -> tuple[list[str], Iterator[list[str]]]:
    """Returns the header row plus a lazy iterator positioned at the first data row."""
    rows = iter_rows(raw, filename)
    headers = next(rows, None)
    if headers is None or not any(headers):
        raise EmptyFileError("File contains no header row")
    return [header.strip() for header in headers], rows


def is_blank(row: list[str]) -> bool:
    return not any(cell.strip() for cell in row)


def has_supported_suffix(filename: str) -> bool:
    lowered = filename.lower()
    return lowered.endswith(CSV_SUFFIX) or lowered.endswith(XLSX_SUFFIX)


def content_type_for(filename: str) -> str:
    """Returns the upload Content-Type for a filename with a supported suffix."""
    suffix = CSV_SUFFIX if filename.lower().endswith(CSV_SUFFIX) else XLSX_SUFFIX
    return CONTENT_TYPES[suffix]
