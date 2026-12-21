"""`/indicators` — the concentration and recurrence indicators (ADR-024, ADR-026, ADR-027): the catalogue, the filtered
rows of one indicator and its downloads: two tables (the list, and the evidence behind one row), each as CSV and
as a typed Excel workbook (.xlsx, whose second sheet is the provenance) and, next to each CSV, a LEIA-ME text with the
provenance (rule, filters, sources, disclaimer). HTTP only: the SQL is in `app/queries/indicators.py`, the file
layouts in `app/indicator_csv.py` and `app/indicator_xlsx.py`. Statistical patterns in public
data, never accusations: every response carries the mandatory disclaimer."""
from decimal import Decimal
from typing import Annotated, Iterator, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import indicator_csv, indicator_xlsx
from app.dependencies import get_db
from app.queries import indicators
from app.queries.entity_ids import INT32_MAX
from app.queries.indicators import IndicatorCatalogue, IndicatorFilters, IndicatorPage
from app.routers.params import IndicatorCodePath, RowKeyPath

router = APIRouter(prefix="/indicators", tags=["indicators"])

CSV_MEDIA_TYPE = "text/csv; charset=utf-8"


def indicator_filters(
    legal_nature_group: Annotated[
        Literal["for_profit", "nonprofit", "public", "unknown"] | None,
        Query(description="Legal-nature group of the supplier; `unknown` = other or not informed")] = None,
    author_kind: Annotated[
        Literal["person", "bancada", "comissao", "relator"] | None,
        Query(description="Kind of the author side (not every indicator has one)")] = None,
    house: Annotated[Literal["camara", "senado"] | None, Query(description="House of the parliamentarian")] = None,
    uf: Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$",
                                    description="UF of the author side (the supplier's UF for `sobreposicao`)")] = None,
    party: Annotated[str | None, Query(min_length=1, max_length=40, description="Party of the parliamentarian")] = None,
    year: Annotated[int | None, Query(ge=0, le=9999, description="Payment year; 0 or absent = all years")] = None,
    min_brl: Annotated[Decimal | None, Query(ge=0, lt=10**13,
                                             description="Minimum of the indicator's ranked money measure")] = None,
) -> IndicatorFilters:
    return IndicatorFilters(legal_nature_group=legal_nature_group, author_kind=author_kind, house=house, uf=uf,
                            party=party, year=year or None, min_brl=min_brl)


Filters = Annotated[IndicatorFilters, Depends(indicator_filters)]


def _csv_response(chunks: Iterator[str], filename: str, rows: int) -> StreamingResponse:
    # `X-Row-Count` lets the page confirm "N linhas" after a download without parsing the file.
    return StreamingResponse(chunks, media_type=CSV_MEDIA_TYPE,
                             headers={"Content-Disposition": f'attachment; filename="{filename}"',
                                      "X-Row-Count": str(rows)})


def _xlsx_response(data: bytes, filename: str, rows: int) -> Response:
    return Response(data, media_type=indicator_xlsx.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Row-Count": str(rows)})


def _text_response(text: str, filename: str) -> Response:
    return Response(text, media_type=indicator_csv.TEXT_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("", response_model=IndicatorCatalogue)
async def get_catalogue(db: AsyncSession = Depends(get_db)):
    return await indicators.get_catalogue(db)


@router.get("/{code}", response_model=IndicatorPage)
async def list_indicator_rows(
    code: IndicatorCodePath,
    filters: Filters,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=INT32_MAX)] = 0,
    db: AsyncSession = Depends(get_db),
):
    return await indicators.list_rows(db, code, filters, limit=limit, offset=offset)


@router.get("/{code}/export.csv")
async def export_indicator(code: IndicatorCodePath, filters: Filters, db: AsyncSession = Depends(get_db)):
    # The rows are read before the response starts (a session must not outlive the request); the CSV text is
    # produced chunk by chunk from them.
    export = await indicators.export_rows(db, code, filters)
    return _csv_response(indicator_csv.list_csv(export), f"{indicator_csv.list_stem(export)}.csv", len(export.rows))


@router.get("/{code}/export.xlsx")
async def export_indicator_xlsx(code: IndicatorCodePath, filters: Filters, db: AsyncSession = Depends(get_db)):
    """The same table as `export.csv` (same filters) as a typed workbook; sheet 2 holds the LEIA-ME."""
    export = await indicators.export_rows(db, code, filters)
    # Building the workbook is CPU work: off the event loop.
    data = await run_in_threadpool(indicator_xlsx.list_xlsx, export)
    return _xlsx_response(data, f"{indicator_csv.list_stem(export)}.xlsx", len(export.rows))


@router.get("/{code}/leia-me.txt")
async def export_indicator_readme(code: IndicatorCodePath, filters: Filters, db: AsyncSession = Depends(get_db)):
    """The provenance of `export.csv` (same filters): rule, filters, sources and load dates, how to open, disclaimer."""
    export = await indicators.export_rows(db, code, filters)
    return _text_response(indicator_csv.list_readme(export), f"{indicator_csv.list_stem(export)}_LEIA-ME.txt")


@router.get("/{code}/{row_key}/evidence.csv")
async def export_evidence(code: IndicatorCodePath, row_key: RowKeyPath, db: AsyncSession = Depends(get_db)):
    export = await indicators.get_evidence(db, code, row_key)
    return _csv_response(indicator_csv.evidence_csv(export), f"{indicator_csv.evidence_stem(export)}.csv",
                         len(export.evidence))


@router.get("/{code}/{row_key}/leia-me.txt")
async def export_evidence_readme(code: IndicatorCodePath, row_key: RowKeyPath, db: AsyncSession = Depends(get_db)):
    export = await indicators.get_evidence(db, code, row_key)
    return _text_response(indicator_csv.evidence_readme(export), f"{indicator_csv.evidence_stem(export)}_LEIA-ME.txt")


@router.get("/{code}/{row_key}/evidence.xlsx")
async def export_evidence_xlsx(code: IndicatorCodePath, row_key: RowKeyPath, db: AsyncSession = Depends(get_db)):
    export = await indicators.get_evidence(db, code, row_key)
    data = await run_in_threadpool(indicator_xlsx.evidence_xlsx, export)
    return _xlsx_response(data, f"{indicator_csv.evidence_stem(export)}.xlsx", len(export.evidence))
