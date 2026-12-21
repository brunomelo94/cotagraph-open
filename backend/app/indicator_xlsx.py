"""The indicator Excel downloads (ADR-027): the CSV tables of `app/indicator_csv.py` as typed .xlsx workbooks.

Sheet 1 **"Dados"** is the CSV's table (same headers, same rows, same column definitions, so the two files
never drift) with typed cells: money (`R$`) and percentages as numbers, counts and years as integers, dates
and months as dates, and CNPJ, amendment codes and every other identifier as text. The header row is bold,
frozen and under an autofilter, and the columns are as wide as their content. Sheet 2 **"Sobre este arquivo"**
is the LEIA-ME: the same blocks the text file renders (indicator, rule and thresholds, filters, sources with
load dates, how to open, generated-at, disclaimer).

The workbook is written in openpyxl's write-only mode: rows go to a temporary file as they are produced,
so the memory held is the one row being written, not the sheet (the largest list is ~12.5k rows). Text is
always stored as a string, never as a formula, so a name that starts with `=` is shown, not evaluated.
Pure formatting like `indicator_csv`: no SQL, no HTTP.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app import indicator_csv as csv_tables
from app.indicator_csv import Block, Column, CSV_FORMATS
from app.queries.indicators import EvidenceExport, ListExport

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATA_SHEET = "Dados"
ABOUT_SHEET = "Sobre este arquivo"

MONEY_FORMAT = '"R$" #,##0.00'
PCT_FORMAT = "0.0"
INT_FORMAT = "0"
DATE_FORMAT = "dd/mm/yyyy"
MONTH_FORMAT = "mm/yyyy"
TEXT_FORMAT = "@"

_NUMBER_FORMATS = {"money": MONEY_FORMAT, "pct": PCT_FORMAT, "int": INT_FORMAT, "date": DATE_FORMAT,
                   "month": MONTH_FORMAT, "cnpj": TEXT_FORMAT, "code": TEXT_FORMAT}

_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", fgColor="E7E5E4")
_HEADER_ALIGNMENT = Alignment(vertical="center")
_ABOUT_WIDTH = 110
_SAMPLE = 300                      # rows looked at to size the columns
_MIN_WIDTH, _MAX_WIDTH = 8, 50
_MIN_WIDTH_OF = {"money": 18, "pct": 12, "date": 13, "month": 11}


def _clean(text: str) -> str:
    """Control characters an .xlsx cannot hold are dropped."""
    return ILLEGAL_CHARACTERS_RE.sub("", text)


def _typed(column: Column, value):
    """The Python value of a cell and whether it is text: None for an empty cell."""
    if value is None or value == "":
        return None, False
    kind = column.kind
    if kind == "money":
        return csv_tables.cents(value), False
    if kind == "pct":
        return csv_tables.tenths(value), False
    if kind == "int":
        return int(value), False
    if kind in ("date", "month"):
        return (value.date() if isinstance(value, datetime) else value), False
    if kind == "cnpj":
        return _clean(csv_tables.plain_cnpj(value)), True
    if kind == "code":
        return _clean(csv_tables.plain_amendment_code(value)), True
    if kind == "years":
        return csv_tables.years(value), True
    return _clean(str(value)), True


def _cell(ws, column: Column, record):
    value, is_text = _typed(column, column.get(record))
    if value is None:
        return None
    number_format = _NUMBER_FORMATS.get(column.kind)
    if is_text and number_format is None and not value.startswith("="):
        return value                                    # plain text: no style, no formula risk
    cell = WriteOnlyCell(ws, value=value)
    if is_text:
        cell.data_type = "s"                            # "=…" stays a string
    if number_format:
        cell.number_format = number_format
    return cell


def _widths(columns: list[Column], records: list) -> list[float]:
    widths = []
    for column in columns:
        longest = len(column.header)
        fmt = CSV_FORMATS[column.kind]
        for record in records[:_SAMPLE]:
            longest = max(longest, len(fmt(column.get(record))))
        width = max(longest + 3, _MIN_WIDTH_OF.get(column.kind, _MIN_WIDTH))
        widths.append(float(min(width, _MAX_WIDTH)))
    return widths


def _data_sheet(wb: Workbook, columns: list[Column], records: list) -> None:
    ws = wb.create_sheet(DATA_SHEET)
    for i, width in enumerate(_widths(columns, records), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"
    header = []
    for column in columns:
        cell = WriteOnlyCell(ws, value=column.header)
        cell.font, cell.fill, cell.alignment = _HEADER_FONT, _HEADER_FILL, _HEADER_ALIGNMENT
        header.append(cell)
    ws.append(header)
    for record in records:
        ws.append([_cell(ws, column, record) for column in columns])
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(records) + 1}"


def _about_sheet(wb: Workbook, blocks: list[Block]) -> None:
    ws = wb.create_sheet(ABOUT_SHEET)
    ws.column_dimensions["A"].width = _ABOUT_WIDTH
    wrap = Alignment(wrap_text=True, vertical="top")
    for kind, text in blocks:
        if kind == "blank":
            ws.append([None])
            continue
        text = _clean(re.sub(r"\s+", " ", text).strip())
        cell = WriteOnlyCell(ws, value=f"- {text}" if kind == "bullet" else text)
        cell.data_type = "s"
        cell.alignment = wrap
        if kind == "title":
            cell.font = Font(bold=True, size=14)
        elif kind == "heading":
            cell.font = _HEADER_FONT
        ws.append([cell])


def _workbook(columns: list[Column], records: list, blocks: list[Block], title: str) -> bytes:
    wb = Workbook(write_only=True)
    wb.properties.title = title
    wb.properties.creator = "Cotagraph"
    _data_sheet(wb, columns, records)
    _about_sheet(wb, blocks)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def list_xlsx(export: ListExport, now: datetime | None = None) -> bytes:
    d = export.definition
    return _workbook(csv_tables.LIST_COLUMNS[d.code], export.rows,
                     csv_tables.list_readme_blocks(export, "xlsx", now), f"Cotagraph: {d.title}")


def evidence_xlsx(export: EvidenceExport, now: datetime | None = None) -> bytes:
    d = export.definition
    return _workbook(csv_tables.evidence_columns(d), export.evidence,
                     csv_tables.evidence_readme_blocks(export, "xlsx", now), f"Cotagraph: evidências, {d.title}")
