"""The indicator .xlsx downloads (ADR-026 follow-up, ADR-027): the same tables as the CSVs, typed.

Every file is opened with openpyxl, the way a spreadsheet does: sheet 1 "Dados" carries the CSV's headers and
rows with typed cells (money and percentages as numbers, integers as integers, dates as dates, CNPJ and
amendment codes as text), a bold frozen header row, an autofilter and column widths; sheet 2 "Sobre este
arquivo" carries the LEIA-ME (rule, filters, sources with load dates, generated-at, disclaimer). The sentinel
world and the expected headers are the ones of the CSV tests: the xlsx must equal its CSV cell by cell.
"""
import io
import re
import time
import tracemalloc
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.queries import indicators as ind
from tests.test_indicators_api import (  # noqa: F401  (`world` is a fixture, imported to be used here)
    CODES, EVIDENCE_AMENDMENT, EVIDENCE_HEADERS, FORBIDDEN, INTERNAL_HEADER_WORDS, LIST_HEADERS, _csv, _filename,
    _num, _rows, world,
)

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATA_SHEET = "Dados"
ABOUT_SHEET = "Sobre este arquivo"
MONEY_FORMAT = '"R$" #,##0.00'


def _workbook(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX_TYPE
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    assert response.content[:2] == b"PK", "an .xlsx is a zip"
    return load_workbook(io.BytesIO(response.content))


def _table(wb):
    """(header, rows of cells) of the data sheet: the header is row 1."""
    ws = wb[DATA_SHEET]
    rows = list(ws.iter_rows())
    return [c.value for c in rows[0]], rows[1:]


def _about(wb) -> str:
    ws = wb[ABOUT_SHEET]
    return "\n".join(str(r[0].value) for r in ws.iter_rows() if r[0].value is not None)


def _assert_same_as_csv(header, cells, csv_rows):
    """Each cell holds what the CSV cell says, as the type the cell's kind calls for."""
    assert len(cells) == len(csv_rows)
    for row_cells, csv_row in zip(cells, csv_rows):
        for name, cell in zip(header, row_cells):
            text = csv_row[name]
            value = cell.value
            if value is None:
                assert text == "", (name, text)
            elif isinstance(value, (datetime, date)):
                pattern = "%m/%Y" if cell.number_format == "mm/yyyy" else "%d/%m/%Y"
                assert value.strftime(pattern) == text, (name, value, text)
            elif isinstance(value, (int, float, Decimal)):
                assert Decimal(str(value)) == _num(text), (name, value, text)
            else:
                assert value == text, (name, value, text)


def _assert_header_styles(ws, header):
    assert ws.freeze_panes == "A2"
    last = f"{get_column_letter(len(header))}{ws.max_row}"
    assert ws.auto_filter.ref == f"A1:{last}"
    assert all(c.font.b for c in ws[1]), "a bold header row"
    for i in range(1, len(header) + 1):
        assert (ws.column_dimensions[get_column_letter(i)].width or 0) >= 8, "a column width is set"


# --- list export ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("code", CODES)
async def test_every_list_xlsx_is_the_csv_table_with_typed_cells(client, world, code):
    params = {"year": 2099}
    csv_header, csv_rows = _csv(await client.get(f"/api/v1/indicators/{code}/export.csv", params=params))
    response = await client.get(f"/api/v1/indicators/{code}/export.xlsx", params=params)
    wb = _workbook(response)
    assert wb.sheetnames == [DATA_SHEET, ABOUT_SHEET]
    header, cells = _table(wb)
    assert header == csv_header == LIST_HEADERS[code]
    assert not [h for h in header for word in INTERNAL_HEADER_WORDS if word in h.lower()]
    assert cells and int(response.headers["x-row-count"]) == len(cells)
    _assert_same_as_csv(header, cells, csv_rows)
    _assert_header_styles(wb[DATA_SHEET], header)
    for row in cells:
        for name, cell in zip(header, row):
            if name.endswith("(R$)"):
                assert cell.data_type == "n" and cell.number_format == MONEY_FORMAT, (name, cell.value)
            elif name.endswith("(%)"):
                assert cell.data_type == "n" and cell.number_format == "0.0", (name, cell.value)
            elif name in ("Posição", "Ano", "Anos distintos", "Autores distintos", "Pagadores da cota",
                          "Beneficiários no ano"):
                assert cell.data_type == "n" and isinstance(cell.value, int), (name, cell.value)
            elif name.startswith("CNPJ"):
                assert cell.data_type == "s" and cell.number_format == "@", (name, cell.value)
                assert cell.value is None or re.fullmatch(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", cell.value)


async def test_list_xlsx_money_is_a_number_that_sums(client, world):
    wb = _workbook(await client.get("/api/v1/indicators/concentracao_coletiva/export.xlsx", params={"year": 2099}))
    header, cells = _table(wb)
    total = cells[0][header.index("Total de emendas no ano (R$)")]
    assert total.value == 6000000 and total.data_type == "n" and total.number_format == MONEY_FORMAT
    share = cells[0][header.index("Parcela do principal autor coletivo (%)")]
    assert share.value == 100.0 and share.data_type == "n"
    cnpj = cells[0][header.index("CNPJ")]
    assert cnpj.value == "99.907.012/0001-00" and cnpj.data_type == "s", "text keeps the leading zeros and the dots"


async def test_list_xlsx_years_and_multi_value_cells_stay_text(client, world):
    wb = _workbook(await client.get("/api/v1/indicators/recorrencia/export.xlsx", params={"year": 2099}))
    header, cells = _table(wb)
    by_name = {r[header.index("Beneficiário")].value: r for r in cells}
    rec = by_name["ZZTEST IND REC LTDA"]
    assert rec[header.index("Anos com pagamento")].value == "2097, 2098, 2099"
    assert rec[header.index("Anos distintos")].value == 3
    assert rec[header.index("Natureza jurídica")].value == "Empresas (fins lucrativos)"
    assert rec[header.index("Total pago no período (R$)")].value == 600000


async def test_list_xlsx_applies_the_same_filters_as_the_csv_and_ignores_paging(client, world):
    params = {"year": 2099, "house": "camara", "min_brl": 650000}
    _, csv_rows = _csv(await client.get("/api/v1/indicators/autor_unico/export.csv", params=params))
    response = await client.get("/api/v1/indicators/autor_unico/export.xlsx", params={**params, "limit": 1, "offset": 5})
    wb = _workbook(response)
    header, cells = _table(wb)
    assert len(cells) == len(csv_rows) == 1
    about = _about(wb)
    assert "- Casa: Câmara" in about and "- Ano de pagamento: 2099" in about
    assert "- Valor mínimo (valor do principal autor): R$ 650.000,00" in about
    assert "legal_nature_group" not in about and "min_brl" not in about
    assert "Linhas de dados: 1" in about


async def test_list_xlsx_second_sheet_is_the_leia_me(client, world):
    for code in CODES:
        response = await client.get(f"/api/v1/indicators/{code}/export.xlsx", params={"year": 2099})
        wb = _workbook(response)
        about = _about(wb)
        flat = re.sub(r"\s+", " ", about.replace(" ", " "))
        d = ind.INDICATORS[code]
        assert about.startswith("COTAGRAPH · LEIA-ME")
        assert d.title in flat and f"({code})" in flat and d.formula in flat
        for heading in ("INDICADOR", "REGRA", "FILTROS", "FONTES E DATAS DE CARGA", "COMO ABRIR", "AVISO LEGAL"):
            assert heading in about, (code, heading)
        assert "Gerado em:" in about and "(horário de Brasília)" in about
        assert f"Arquivo: {_filename(response)}" in about
        assert ind.DISCLAIMER_PT in flat
        for threshold in d.thresholds:
            assert threshold.label in flat
        for word in FORBIDDEN:
            assert word not in flat.replace(ind.DISCLAIMER_PT, "").lower(), (code, word)
        assert ".csv" not in about and "BOM" not in about, "the CSV's how-to-open does not belong here"
        assert not wb[ABOUT_SHEET].freeze_panes


async def test_list_xlsx_sources_and_load_dates(client, world):
    about = _about(_workbook(await client.get("/api/v1/indicators/sobreposicao/export.xlsx", params={"year": 2099})))
    flat = re.sub(r"\s+", " ", about.replace(" ", " "))
    assert re.search(r"Portal da Transparência/CGU.*TEST-API-2099: carregada em 09/11/2098 12:00 UTC", flat)
    assert re.search(r"Câmara dos Deputados, cota parlamentar \(CEAP\) — TEST-API-2099: carregada em 08/11/2098 08:30 UTC", flat)
    assert re.search(r"Senado Federal, cota parlamentar \(CEAPS\) — TEST-API-2099: carregada em 08/11/2098 09:45 UTC", flat)


async def test_list_xlsx_file_name_is_the_csv_name_with_the_xlsx_extension(client, world):
    params = {"year": 2099, "legal_nature_group": "for_profit"}
    csv_response = await client.get("/api/v1/indicators/recorrencia/export.csv", params=params)
    response = await client.get("/api/v1/indicators/recorrencia/export.xlsx", params=params)
    assert _filename(response) == _filename(csv_response).replace(".csv", ".xlsx")
    assert re.fullmatch(r"cotagraph_recorrencia_empresas_2099_\d{4}-\d{2}-\d{2}\.xlsx", _filename(response))
    assert not re.search(r"person_|supplier_|author_|beneficiary_", _filename(response))


async def test_list_xlsx_errors_match_the_csv(client, world):
    assert (await client.get("/api/v1/indicators/nope/export.xlsx")).status_code == 404
    assert (await client.get("/api/v1/indicators/recorrencia/export.xlsx", params={"year": "x"})).status_code == 422
    assert (await client.get("/api/v1/indicators/sobreposicao/export.xlsx", params={"house": "camara"})).status_code == 422


async def test_an_empty_list_is_still_a_valid_workbook(client, world):
    response = await client.get("/api/v1/indicators/concentracao_coletiva/export.xlsx",
                                params={"year": 2099, "min_brl": 10**12})
    wb = _workbook(response)
    header, cells = _table(wb)
    assert header == LIST_HEADERS["concentracao_coletiva"] and cells == []
    assert response.headers["x-row-count"] == "0"
    assert "Linhas de dados: 0" in _about(wb)


# --- evidence export --------------------------------------------------------------------------------------

@pytest.mark.parametrize("code", CODES)
async def test_every_evidence_xlsx_is_the_csv_table_with_typed_cells(client, world, code):
    for row in await _rows(client, code):
        key = row["row_key"]
        csv_header, csv_rows = _csv(await client.get(f"/api/v1/indicators/{code}/{key}/evidence.csv"))
        response = await client.get(f"/api/v1/indicators/{code}/{key}/evidence.xlsx")
        wb = _workbook(response)
        assert wb.sheetnames == [DATA_SHEET, ABOUT_SHEET]
        header, cells = _table(wb)
        assert header == csv_header == EVIDENCE_HEADERS.get(code, EVIDENCE_AMENDMENT)
        assert cells and int(response.headers["x-row-count"]) == len(cells)
        _assert_same_as_csv(header, cells, csv_rows)
        _assert_header_styles(wb[DATA_SHEET], header)
        value_column = [i for i, h in enumerate(header) if h.startswith("Valor")][0]
        total = sum(Decimal(str(r[value_column].value)) for r in cells)
        assert total == Decimal(str(row["total_brl"])), (code, key)      # the evidence adds up, as numbers
        for r in cells:
            assert r[value_column].number_format == MONEY_FORMAT
            for name, cell in zip(header, r):
                if name.startswith("CNPJ") and cell.value is not None:
                    assert cell.data_type == "s" and cell.number_format == "@"
                if name == "Código da emenda" and cell.value:
                    assert cell.data_type == "s" and cell.number_format == "@"
                if name == "Identificador da linha na fonte":
                    assert cell.data_type == "s" and len(cell.value) == 64
        about = _about(wb)
        assert f"Arquivo: {_filename(response)}" in about and ind.DISCLAIMER_PT in re.sub(r"\s+", " ", about)
        assert "LINHA DO INDICADOR" in about and "O QUE O ARQUIVO CONTÉM" in about
        assert not re.search(r"(person|author|supplier|beneficiary)_\d+", about)


async def test_quota_evidence_dates_are_dates_and_months_are_months(client, world):
    row = (await _rows(client, "cota_compartilhada"))[0]
    wb = _workbook(await client.get(f"/api/v1/indicators/cota_compartilhada/{row['row_key']}/evidence.xlsx"))
    header, cells = _table(wb)
    day = cells[0][header.index("Data da despesa")]
    month = cells[0][header.index("Mês da despesa")]
    if day.value is not None:
        assert isinstance(day.value, datetime) and day.number_format == "dd/mm/yyyy"
    assert isinstance(month.value, datetime) and month.value.day == 1 and month.number_format == "mm/yyyy"


async def test_amendment_evidence_code_is_text_and_the_payment_month_a_date(client, world):
    row = (await _rows(client, "autor_unico"))[0]
    wb = _workbook(await client.get(f"/api/v1/indicators/autor_unico/{row['row_key']}/evidence.xlsx"))
    header, cells = _table(wb)
    code = cells[0][header.index("Código da emenda")]
    assert code.data_type == "s" and code.number_format == "@" and isinstance(code.value, str)
    month = cells[0][header.index("Mês do pagamento")]
    assert isinstance(month.value, datetime) and month.number_format == "mm/yyyy"
    year = cells[0][header.index("Ano da emenda")]
    assert isinstance(year.value, int) and year.number_format == "0", "a year is not 2.099,00"


async def test_evidence_xlsx_name_and_errors(client, world):
    row = (await _rows(client, "recorrencia"))[0]
    csv_response = await client.get(f"/api/v1/indicators/recorrencia/{row['row_key']}/evidence.csv")
    response = await client.get(f"/api/v1/indicators/recorrencia/{row['row_key']}/evidence.xlsx")
    assert _filename(response) == _filename(csv_response).replace(".csv", ".xlsx")
    assert _filename(response).startswith("cotagraph_evidencias_recorrencia_")
    assert (await client.get("/api/v1/indicators/nope/x.y/evidence.xlsx")).status_code in (404, 422)
    assert (await client.get("/api/v1/indicators/recorrencia/supplier_1.2000/evidence.xlsx")).status_code == 404
    assert (await client.get("/api/v1/indicators/recorrencia/BAD KEY/evidence.xlsx")).status_code == 422


async def test_no_workbook_carries_a_cpf_or_names_a_masked_individual(client, world):
    for code in CODES:
        for row in await _rows(client, code):
            for path in (f"/api/v1/indicators/{code}/{row['row_key']}/evidence.xlsx",):
                about_and_data = _all_text(_workbook(await client.get(path)))
                assert not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", about_and_data), path
                assert not re.search(r"(?<!\d)\d{11}(?!\d)", about_and_data), path


def _all_text(wb) -> str:
    return "\n".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)


# --- cell safety and size ---------------------------------------------------------------------------------

def _row(**over):
    base = dict(row_key="supplier_1.2099", rank=1, year=2099, years=None, legal_nature_group="for_profit",
                supplier=ind.SupplierRef(entity_id="supplier_1", name="ACME", cnpj="00360305000104", kind="company"),
                payer=ind.PayerRef(entity_id="person_1", name="FULANO", kind="person"), payers=[], supplier_uf="BA",
                author_uf="BA", party="PX", house="camara", houses=None, measure_brl=1000.5, total_brl=1000.5,
                top_brl=1000.5, share_pct=85.25, payer_count=1, beneficiary_count=2, year_count=None,
                amendment_brl=None, quota_brl=None)
    return ind.IndicatorRow(**{**base, **over})


def _list_export(rows, code="autor_unico"):
    return ind.ListExport(ind.INDICATORS[code], ind.IndicatorFilters(), rows, [])


def test_text_cells_are_never_formulas():
    """A name that looks like a formula is stored as a string: Excel shows it, never evaluates it."""
    from app import indicator_xlsx

    evil = '=HYPERLINK("http://evil.example","x")'
    export = _list_export([_row(supplier=ind.SupplierRef(entity_id="supplier_1", name=evil, cnpj="=1+1", kind="company"),
                                payer=ind.PayerRef(entity_id="person_1", name="+SUM(A1)", kind="person"),
                                party="@x")])
    wb = load_workbook(io.BytesIO(indicator_xlsx.list_xlsx(export)))
    ws = wb[DATA_SHEET]
    header = [c.value for c in ws[1]]
    for name, expected in (("Fornecedor", evil), ("CNPJ", "=1+1"), ("Principal autor", "+SUM(A1)"), ("Partido", "@x")):
        cell = ws.cell(row=2, column=header.index(name) + 1)
        assert cell.data_type == "s" and cell.value == expected, name


def test_a_twelve_digit_amendment_code_and_a_cnpj_are_text_in_the_sheet():
    from app import indicator_xlsx

    evidence = {"amendment_code": "202039270001", "beneficiary_cnpj": "00360305000104", "evidence_kind": "amendment",
                "payment_month": date(2020, 6, 1), "value_brl": Decimal("1234.5"), "amendment_year": 2020,
                "source_file": "f", "source_row_hash": "h" * 64}
    export = ind.EvidenceExport(ind.INDICATORS["autor_unico"], _row(), [evidence], [])
    ws = load_workbook(io.BytesIO(indicator_xlsx.evidence_xlsx(export)))[DATA_SHEET]
    header = [c.value for c in ws[1]]
    code, cnpj, value = (ws.cell(row=2, column=header.index(h) + 1) for h in
                         ("Código da emenda", "CNPJ do beneficiário", "Valor pago (R$)"))
    assert code.value == "2020-3927-0001" and code.data_type == "s"
    assert cnpj.value == "00.360.305/0001-04" and cnpj.data_type == "s"
    assert value.value == 1234.5 and value.number_format == MONEY_FORMAT


def test_a_none_and_unusual_values_do_not_break_the_workbook():
    from app import indicator_xlsx

    export = _list_export([_row(top_brl=None, share_pct=None, party=None, house=None, supplier_uf=None,
                                payer=None, payer_count=None)])
    wb = load_workbook(io.BytesIO(indicator_xlsx.list_xlsx(export)))
    _, cells = _table(wb)
    assert any(c.value is None for c in cells[0])
    assert cells[0][0].value == 1


def test_the_largest_export_is_bounded_in_memory_and_time():
    """~12.5k rows (the largest list today) are written with a bounded extra memory and in a few seconds."""
    from app import indicator_xlsx

    rows = [_row(row_key=f"supplier_{i}.2099", rank=i + 1,
                 supplier=ind.SupplierRef(entity_id=f"supplier_{i}", name=f"EMPRESA {i} LTDA",
                                          cnpj=f"{i:014d}", kind="company"))
            for i in range(12_500)]
    export = _list_export(rows)
    tracemalloc.start()
    started = time.perf_counter()
    data = indicator_xlsx.list_xlsx(export)
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(data) > 100_000
    assert peak < 60 * 1024 * 1024, f"peak {peak / 1e6:.1f} MB"
    assert elapsed < 20, f"{elapsed:.1f} s"
    ws = load_workbook(io.BytesIO(data), read_only=True)[DATA_SHEET]
    assert sum(1 for _ in ws.iter_rows()) == 12_501
