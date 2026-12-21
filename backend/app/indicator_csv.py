"""The indicator downloads (ADR-026, superseding ADR-024 §8): a clean CSV table and a companion LEIA-ME text.

**The CSV is a table, nothing else**: UTF-8 BOM, `;` separator, decimal comma, the header on line 1 and one
record per line, so Excel, LibreOffice, Google Sheets and pandas read it as a table. Headers are pt-BR and
only the columns the indicator uses (the same columns as the table on `/indicadores`, plus the split of
`Partido-UF`); enums are the pt-BR labels of `app/indicator_labels.py`; identifiers a spreadsheet would mangle
are written as readable text (CNPJ `00.360.305/0001-04`, amendment code `2020-3927-0001`); dates are
`dd/mm/aaaa`, months `mm/aaaa`, year lists `2020, 2021`. No internal id leaves the API in a user column.

**Everything that is not a record lives in the LEIA-ME text** (`list_readme` / `evidence_readme`, the same
filters as the CSV): the indicator, its rule and thresholds, the filters in use, the sources and their load
dates, how to open the file, when it was generated and the mandatory disclaimer. The page shows the same text.

**The column definitions are shared with the Excel downloads** (`app/indicator_xlsx.py`, ADR-027): a column is
a header, a kind (`text`, `int`, `money`, `pct`, `cnpj`, `code`, `date`, `month`, `years`) and a getter of the
typed value. The CSV formats each value by its kind (`CSV_FORMATS`); the .xlsx writes it as a typed cell. The
LEIA-ME is built as blocks (`readme_blocks`) that the text file renders as wrapped lines and the .xlsx as
the rows of its second sheet.

Pure formatting over the typed results of `app/queries/indicators.py`: no SQL, no HTTP (the router wraps
the chunks in a StreamingResponse). Every text cell is guarded against spreadsheet formula injection;
numbers are formatted from numbers, never from text.
"""
from __future__ import annotations

import csv
import io
import re
import textwrap
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Iterable, Iterator, Literal, NamedTuple

from app import indicator_labels as labels
from app.queries.indicators import (
    DISCLAIMER_PT, EvidenceExport, IndicatorDef, IndicatorFilters, IndicatorRow, ListExport, SourceLoad, Threshold,
)

_BATCH = 500
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_BRT = timezone(timedelta(hours=-3))      # Brazil has no daylight saving time since 2019
TEXT_MEDIA_TYPE = "text/plain; charset=utf-8"


# --- cell formatting -----------------------------------------------------------------------------------

def csv_text(value) -> str:
    """A text cell: empty for None, and never starting a spreadsheet formula (a leading `'` defuses it)."""
    if value is None:
        return ""
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def _decimal(value: float | Decimal) -> Decimal:
    """Exact for a Decimal; the shortest round-trip text of a float (a numeric(18,2) survives the trip)."""
    return value if isinstance(value, Decimal) else Decimal(repr(value))


def cents(value: float | Decimal) -> Decimal:
    """The value rounded to two decimals (the exact number behind `money`, and the .xlsx money cell)."""
    return _decimal(value).quantize(Decimal("0.01"))


def tenths(value: float | Decimal) -> Decimal:
    """The value rounded to one decimal (the exact number behind `pct`, and the .xlsx percentage cell)."""
    return _decimal(value).quantize(Decimal("0.1"))


def money(value: float | Decimal | None) -> str:
    """Two decimals with a decimal comma and no thousands separator (`6000000,00`)."""
    return "" if value is None else f"{cents(value)}".replace(".", ",")


def pct(value: float | None) -> str:
    return "" if value is None else f"{tenths(value)}".replace(".", ",")


def num(value) -> str:
    return "" if value is None else str(value)


def brl(value: float | Decimal | None) -> str:
    """Prose money with a thousands separator, for the LEIA-ME (`R$ 5.000.000,00`)."""
    if value is None:
        return ""
    whole, cents = f"{_decimal(value).quantize(Decimal('0.01')):,.2f}".split(".")
    return f"R$ {whole.replace(',', '.')},{cents}"


def plain_cnpj(value: str | None) -> str:
    """`00.360.305/0001-04` from 14 digits (anything else unchanged): text with punctuation, so a spreadsheet
    keeps the leading zeros. No formula guard: the .xlsx stores text as a string."""
    if value and re.fullmatch(r"\d{14}", value):
        return f"{value[:2]}.{value[2:5]}.{value[5:8]}/{value[8:12]}-{value[12:]}"
    return value or ""


def cnpj(value: str | None) -> str:
    return csv_text(plain_cnpj(value))


def plain_amendment_code(value: str | None) -> str:
    """`2020-3927-0001` from the 12-digit SIOP code (a bare 12-digit number becomes `2,02E+11` in Excel);
    the synthetic `SI-…` codes are kept. Remove the hyphens to search the code at the Portal da Transparência."""
    if value and re.fullmatch(r"\d{12}", value):
        return f"{value[:4]}-{value[4:8]}-{value[8:]}"
    return value or ""


def amendment_code(value: str | None) -> str:
    return csv_text(plain_amendment_code(value))


def years(values: list[int] | None) -> str:
    return ", ".join(str(y) for y in values) if values else ""


def day(value: date | None) -> str:
    """`dd/mm/aaaa`."""
    return "" if value is None else value.strftime("%d/%m/%Y")


def month(value: date | None) -> str:
    """`mm/aaaa`, for a date that stands for a whole month."""
    return "" if value is None else value.strftime("%m/%Y")


def _year_month(year: int | None, mon: int | None) -> date | None:
    """The first day of a quota expense's month (the cell is a month, shown `mm/aaaa`)."""
    return None if year is None or mon is None else date(year, mon, 1)


# --- columns: a header, a kind and the typed value; the CSV and the .xlsx each render the kind -------------

Kind = Literal["text", "int", "money", "pct", "cnpj", "code", "date", "month", "years"]


class Column(NamedTuple):
    header: str
    kind: Kind
    get: Callable[[Any], Any]


CSV_FORMATS: dict[str, Callable[[Any], str]] = {
    "text": csv_text, "int": num, "money": money, "pct": pct, "cnpj": cnpj, "code": amendment_code,
    "date": day, "month": month, "years": years,
}


def csv_record(columns: list[Column], record) -> list[str]:
    return [CSV_FORMATS[c.kind](c.get(record)) for c in columns]


# --- the list table ------------------------------------------------------------------------------------

def _payers(r: IndicatorRow):
    return r.payers or ([r.payer] if r.payer else [])


def _houses(r: IndicatorRow) -> str:
    return " e ".join(labels.house(h) for h in r.houses) if r.houses else labels.house(r.house)


_RANK = Column("Posição", "int", lambda r: r.rank)
_YEAR = Column("Ano", "int", lambda r: r.year)
_YEARS = Column("Anos com pagamento", "years", lambda r: r.years)
_CNPJ = Column("CNPJ", "cnpj", lambda r: r.supplier.cnpj)
_NATURE = Column("Natureza jurídica", "text", lambda r: labels.legal_nature_group(r.legal_nature_group))
_PARTY = Column("Partido", "text", lambda r: r.party)
_HOUSE = Column("Casa", "text", _houses)


def _share(header: str) -> Column:
    return Column(header, "pct", lambda r: r.share_pct)


def _supplier(header: str) -> Column:
    return Column(header, "text", lambda r: r.supplier.name)


def _supplier_uf(header: str) -> Column:
    return Column(header, "text", lambda r: r.supplier_uf)


def _author_uf(header: str) -> Column:
    return Column(header, "text", lambda r: r.author_uf)


def _payer(header: str) -> Column:
    return Column(header, "text", lambda r: r.payer.name if r.payer else "")


def _payer_kind(header: str) -> Column:
    return Column(header, "text", lambda r: labels.author_kind(r.payer.kind if r.payer else None))


def _money(header: str, pick: Callable[[IndicatorRow], float | None]) -> Column:
    return Column(header, "money", pick)


def _count(header: str, pick: Callable[[IndicatorRow], int | None]) -> Column:
    return Column(header, "int", pick)


def _entity_list(r: IndicatorRow, pick: Callable) -> str:
    """`dirigente_comum`: one value per entity of the set, in the order of the parliamentarian's money."""
    return "; ".join(pick(e) for e in r.entities)


LIST_COLUMNS: dict[str, list[Column]] = {
    "sobreposicao": [
        _RANK, _supplier("Fornecedor"), _CNPJ, _NATURE, _supplier_uf("UF do fornecedor"), _YEARS,
        _money("Emendas (R$)", lambda r: r.amendment_brl), _money("Cota parlamentar (R$)", lambda r: r.quota_brl),
        _count("Pagadores da cota", lambda r: r.payer_count), _money("Total (R$)", lambda r: r.total_brl),
    ],
    "autor_unico": [
        _RANK, _YEAR, _supplier("Fornecedor"), _CNPJ, _NATURE, _supplier_uf("UF do fornecedor"),
        _payer("Principal autor"), _PARTY, _author_uf("UF do autor"), _HOUSE,
        _share("Parcela do principal autor (%)"), _money("Valor do principal autor (R$)", lambda r: r.top_brl),
        _count("Autores distintos", lambda r: r.payer_count),
        _money("Total de emendas no ano (R$)", lambda r: r.total_brl),
    ],
    "concentracao_autor": [
        _RANK, _YEAR, _payer("Parlamentar"), _PARTY, _author_uf("UF do parlamentar"), _HOUSE,
        _supplier("Principal beneficiário"), Column("CNPJ do principal beneficiário", "cnpj", _CNPJ.get), _NATURE,
        _share("Parcela do principal beneficiário (%)"),
        _money("Valor do principal beneficiário (R$)", lambda r: r.top_brl),
        _count("Beneficiários no ano", lambda r: r.beneficiary_count),
        _money("Total de emendas no ano (R$)", lambda r: r.total_brl),
    ],
    "concentracao_coletiva": [
        _RANK, _YEAR, _supplier("Ente público"), _CNPJ, _supplier_uf("UF do ente"),
        _payer_kind("Tipo de autor coletivo"), _payer("Principal autor coletivo"),
        _share("Parcela do principal autor coletivo (%)"), _money("Valor do principal autor (R$)", lambda r: r.top_brl),
        _count("Autores distintos", lambda r: r.payer_count),
        _money("Total de emendas no ano (R$)", lambda r: r.total_brl),
    ],
    "cota_compartilhada": [
        _RANK, _YEAR, _supplier("Fornecedor"), _CNPJ, _supplier_uf("UF do fornecedor"),
        Column("Parlamentares", "text", lambda r: "; ".join(p.name for p in _payers(r))),
        _author_uf("UF dos parlamentares"), Column("Casas", "text", _houses),
        _money("Total da cota no ano (R$)", lambda r: r.total_brl),
    ],
    "fora_da_uf": [
        _RANK, _YEAR, _payer("Parlamentar"), _PARTY, _author_uf("UF do parlamentar"), _HOUSE,
        _supplier("Fornecedor"), _CNPJ, _NATURE, _supplier_uf("UF do fornecedor"),
        _money("Valor pago fora da UF no ano (R$)", lambda r: r.total_brl),
    ],
    "recorrencia": [
        _RANK, _payer("Autor"), _payer_kind("Tipo de autor"), _PARTY, _author_uf("UF do autor"), _HOUSE,
        _supplier("Beneficiário"), _CNPJ, _NATURE, _supplier_uf("UF do beneficiário"), _YEARS,
        _count("Anos distintos", lambda r: r.year_count), _money("Total pago no período (R$)", lambda r: r.total_brl),
    ],
    "inicio_recente": [
        _RANK, _supplier("Fornecedor"), _CNPJ, _NATURE, _supplier_uf("UF do fornecedor"),
        Column("Início de atividade", "date", lambda r: r.opening_date),
        Column("Mês do primeiro pagamento", "month", lambda r: r.first_payment_month),
        _count("Dias até o primeiro pagamento", lambda r: r.days_to_first_payment), _YEARS,
        _money("Emendas nos primeiros 12 meses (R$)", lambda r: r.amendment_brl),
        _money("Cota parlamentar nos primeiros 12 meses (R$)", lambda r: r.quota_brl),
        _count("Pagadores", lambda r: r.payer_count),
        _money("Total nos primeiros 12 meses (R$)", lambda r: r.total_brl),
    ],
    "dirigente_comum": [
        _RANK, _payer("Parlamentar"), _PARTY, _author_uf("UF do parlamentar"), _HOUSE,
        Column("Entidade principal", "text", lambda r: r.supplier.name),
        Column("CNPJ da entidade principal", "cnpj", _CNPJ.get),
        Column("Entidades (nome e CNPJ)", "text",
               lambda r: _entity_list(r, lambda e: f"{e.supplier.name} ({plain_cnpj(e.supplier.cnpj)})")),
        Column("Naturezas jurídicas", "text", lambda r: "; ".join(dict.fromkeys(
            labels.legal_nature_group(e.legal_nature_group) for e in r.entities))),
        _count("Entidades no conjunto", lambda r: r.entity_count),
        _count("Pessoas do QSA em comum", lambda r: r.partner_count),
        Column("Parcela do parlamentar no recebido de cada entidade (em %)", "text",
               lambda r: _entity_list(r, lambda e: pct(e.share_pct))),
        _share("Menor parcela do parlamentar no recebido (%)"),
        Column("Caminho do pagamento por entidade", "text",
               lambda r: _entity_list(r, lambda e: labels.payment_path(e.payment_path))),
        Column("Caminho do pagamento", "text", lambda r: labels.payment_path(r.payment_path)), _YEARS,
        Column("Mês do primeiro pagamento", "month", lambda r: r.first_payment_month),
        _money("Total pago pelo parlamentar às entidades (R$)", lambda r: r.total_brl),
    ],
}


def list_headers(code: str) -> list[str]:
    return [c.header for c in LIST_COLUMNS[code]]


# --- the evidence table --------------------------------------------------------------------------------

Evidence = dict

_FILE = Column("Arquivo de origem", "text", lambda e: e.get("source_file"))
_ROW_ID = Column("Identificador da linha na fonte", "text", lambda e: e.get("source_row_hash"))
_DATE = Column("Data da despesa", "date", lambda e: e.get("expense_date"))
_CATEGORY = Column("Categoria", "text", lambda e: e.get("category"))
_DOCUMENT = Column("Número do documento", "text", lambda e: e.get("document_number"))
_CODE = Column("Código da emenda", "code", lambda e: e.get("amendment_code"))
_TYPE = Column("Tipo de emenda", "text", lambda e: labels.amendment_type(e.get("type")))
_CONVENIOS = Column("Convênios", "text", lambda e: (e.get("convenio_numbers") or "").replace("|", ", "))
_QUOTA_MONTH = lambda e: _year_month(e.get("year"), e.get("month"))                               # noqa: E731
_HOUSE_OF = lambda e: labels.house(e.get("house"))                                                # noqa: E731
_IS_AMENDMENT = lambda e: e.get("evidence_kind") == "amendment"                                   # noqa: E731

EVIDENCE_AMENDMENT: list[Column] = [
    _CODE, Column("Ano da emenda", "int", lambda e: e.get("amendment_year")), _TYPE,
    Column("Autor", "text", lambda e: e.get("author_name")),
    Column("Mês do pagamento", "month", lambda e: e.get("payment_month")),
    Column("Beneficiário", "text", lambda e: e.get("beneficiary_name")),
    Column("CNPJ do beneficiário", "cnpj", lambda e: e.get("beneficiary_cnpj")), _CONVENIOS,
    Column("Valor pago (R$)", "money", lambda e: e.get("value_brl")), _FILE, _ROW_ID,
]
EVIDENCE_QUOTA: list[Column] = [
    Column("Casa", "text", _HOUSE_OF), Column("Parlamentar", "text", lambda e: e.get("person_name")),
    Column("Mês da despesa", "month", _QUOTA_MONTH), _DATE, _CATEGORY, _DOCUMENT,
    Column("Fornecedor", "text", lambda e: e.get("beneficiary_name")),
    Column("CNPJ do fornecedor", "cnpj", lambda e: e.get("beneficiary_cnpj")),
    Column("Valor líquido (R$)", "money", lambda e: e.get("net_brl")), _FILE, _ROW_ID,
]
# An indicator whose evidence is both: one extra column says which kind a row is, and the shared columns
# (period, who paid, house, who received, CNPJ, value) are single so a spreadsheet can sum them.
EVIDENCE_BOTH: list[Column] = [
    Column("Tipo de pagamento", "text", lambda e: labels.evidence_kind(e.get("evidence_kind"))),
    Column("Período (mm/aaaa)", "month",
           lambda e: e.get("payment_month") if _IS_AMENDMENT(e) else _QUOTA_MONTH(e)),
    Column("Autor ou parlamentar", "text",
           lambda e: e.get("author_name") if _IS_AMENDMENT(e) else e.get("person_name")),
    Column("Casa", "text", _HOUSE_OF),
    Column("Beneficiário ou fornecedor", "text", lambda e: e.get("beneficiary_name")),
    Column("CNPJ", "cnpj", lambda e: e.get("beneficiary_cnpj")),
    Column("Valor (R$)", "money", lambda e: e.get("value_brl") if _IS_AMENDMENT(e) else e.get("net_brl")),
    _CODE, _TYPE, _CONVENIOS, _DATE, _CATEGORY, _DOCUMENT, _FILE, _ROW_ID,
]


def evidence_columns(d: IndicatorDef) -> list[Column]:
    kinds = set(d.evidence)
    if kinds == {"amendment"}:
        return EVIDENCE_AMENDMENT
    if kinds == {"quota"}:
        return EVIDENCE_QUOTA
    return EVIDENCE_BOTH


def evidence_headers(d: IndicatorDef) -> list[str]:
    return [c.header for c in evidence_columns(d)]


# --- streaming -----------------------------------------------------------------------------------------

def _stream(columns: list[Column], records: Iterable) -> Iterator[str]:
    """BOM, header row, then the records in batches. Nothing precedes the header."""
    buffer = io.StringIO()
    buffer.write("﻿")
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow([c.header for c in columns])
    n = 0
    for record in records:
        writer.writerow(csv_record(columns, record))
        n += 1
        if n % _BATCH == 0:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
    yield buffer.getvalue()


def list_csv(export: ListExport) -> Iterator[str]:
    return _stream(LIST_COLUMNS[export.definition.code], export.rows)


def evidence_csv(export: EvidenceExport) -> Iterator[str]:
    return _stream(evidence_columns(export.definition), export.evidence)


# --- filenames -----------------------------------------------------------------------------------------

_NATURE_SLUGS = {"for_profit": "empresas", "nonprofit": "sem-fins-lucrativos", "public": "entes-publicos",
                 "unknown": "outras-naturezas"}


def slug(text: str | None, limit: int = 40) -> str:
    """Lower-case ASCII words joined by hyphens (`Ministério da Saúde` → `ministerio-da-saude`)."""
    ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:limit].strip("-")


def _min_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def filter_slugs(f: IndicatorFilters) -> list[str]:
    """The filters in use as short filename parts, in the fixed order of `IndicatorFilters.active()`."""
    out: list[str] = []
    if f.legal_nature_group:
        out.append(_NATURE_SLUGS.get(f.legal_nature_group, slug(f.legal_nature_group)))
    if f.author_kind:
        out.append("autor-" + slug(labels.author_kind(f.author_kind)))
    if f.house:
        out.append(slug(labels.house(f.house)))
    if f.uf:
        out.append("uf-" + slug(f.uf))
    if f.party:
        out.append("partido-" + slug(f.party, 20))
    if f.year:
        out.append(str(f.year))
    if f.min_brl is not None:
        out.append("min-" + _min_text(f.min_brl))
    return [p for p in out if p]


def _today(now: datetime | None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(_BRT).strftime("%Y-%m-%d")


def list_stem(export: ListExport, now: datetime | None = None) -> str:
    """`cotagraph_recorrencia_empresas_2025_2026-11-11` (no extension, no internal id)."""
    parts = ["cotagraph", slug(export.definition.code.replace("_", "-")),
             "_".join(filter_slugs(export.filters)) or "sem-filtros", _today(now)]
    return "_".join(parts)


def evidence_stem(export: EvidenceExport, now: datetime | None = None) -> str:
    """`cotagraph_evidencias_recorrencia_fulano-de-tal_empresa-x-ltda_2026-11-11`: who, to whom, when."""
    r = export.row
    who = slug(r.payer.name, 30) if r.payer else (slug(" ".join(p.name for p in r.payers), 30) if r.payers else "")
    parts = ["cotagraph", "evidencias", slug(export.definition.code.replace("_", "-")), who, slug(r.supplier.name, 30),
             str(r.year) if r.year is not None else "", _today(now)]
    return "_".join(p for p in parts if p)


# --- the LEIA-ME text ----------------------------------------------------------------------------------

_WIDTH = 100


def _threshold(t: Threshold) -> str:
    if t.unit == "brl":
        value = brl(Decimal(repr(t.value)))
    elif t.unit == "pct":
        value = f"{t.value:g} %"
    else:
        value = f"{t.value:g}"
    return f"{t.label}: {value}"


def _loaded_at(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M\u00a0UTC")


def filter_pairs(d: IndicatorDef, f: IndicatorFilters) -> list[tuple[str, str]]:
    """The filters in use as (pt-BR name, pt-BR value) pairs."""
    out: list[tuple[str, str]] = []
    if f.legal_nature_group:
        out.append(("Natureza jurídica", labels.legal_nature_group(f.legal_nature_group)))
    if f.author_kind:
        out.append(("Tipo de autor", labels.author_kind(f.author_kind)))
    if f.house:
        out.append(("Casa", labels.house(f.house)))
    if f.uf:
        out.append(("UF do fornecedor" if "supplier_uf" in d.uf_sql else "UF do autor", f.uf.upper()))
    if f.party:
        out.append(("Partido", f.party))
    if f.year:
        out.append(("Ano de pagamento", str(f.year)))
    if f.min_brl is not None:
        out.append((f"Valor mínimo ({d.ranked_by})", brl(f.min_brl)))
    return out


def _wrap(text: str, indent: str = "") -> list[str]:
    return textwrap.wrap(re.sub(r"\s+", " ", text).strip(), _WIDTH, initial_indent=indent,
                         subsequent_indent=indent or "") or [""]


def _source_items(loads: list[SourceLoad]) -> list[str]:
    items = []
    for load in loads:
        if load.partitions:
            parts = "; ".join(f"{key}: carregada em {_loaded_at(at)}" for key, at in load.partitions)
        else:
            parts = "nenhuma carga registrada"
        items.append(f"{load.label[0].upper()}{load.label[1:]} — {parts}")
    return items


_HOW_TO_OPEN = {
    "csv": [
        "O arquivo é uma tabela: a linha 1 traz os nomes das colunas e cada linha seguinte é um registro.",
        "Codificação UTF-8 (com marca BOM), colunas separadas por ponto e vírgula (;) e decimais com vírgula, "
        "como no Excel em português. No Excel, abra com um duplo clique ou use Dados > De Texto/CSV.",
        "Valores em reais (R$) sem separador de milhar, por exemplo 6000000,00. Percentuais sem o símbolo %, "
        "por exemplo 85,3. Datas no formato dd/mm/aaaa, meses mm/aaaa e listas de anos separadas por vírgula.",
        "O CNPJ aparece formatado (00.000.000/0000-00) e o código da emenda em grupos de quatro dígitos separados por "
        "hífen (2020-3927-0001), para que a planilha não os converta em número; retire os hífens e a pontuação para "
        "pesquisar no Portal da Transparência.",
        "Se os acentos aparecerem errados (por exemplo, Ã© no lugar de é), o programa abriu o arquivo com a "
        "codificação errada: importe-o escolhendo UTF-8 (no Excel, Dados > De Texto/CSV, origem 65001: UTF-8) ou "
        "baixe a planilha Excel (.xlsx), que não tem esse problema.",
    ],
    "xlsx": [
        "A aba Dados traz a tabela: a linha 1 (fixa, com filtros) traz os nomes das colunas e cada linha seguinte é "
        "um registro. Esta aba, Sobre este arquivo, traz a origem e as regras do arquivo.",
        "Valores em reais (R$) e percentuais são números, que somam e ordenam como tal; datas são datas, e meses "
        "aparecem como mm/aaaa. Listas de anos são texto, separadas por vírgula.",
        "O CNPJ aparece formatado (00.000.000/0000-00) e o código da emenda em grupos de quatro dígitos separados por "
        "hífen (2020-3927-0001), gravados como texto para que a planilha não os converta em número; retire os hífens "
        "e a pontuação para pesquisar no Portal da Transparência.",
        "O arquivo abre no Excel, no LibreOffice e no Google Planilhas (inclusive no aplicativo do celular), sem "
        "ajuste de codificação.",
    ],
}

Format = Literal["csv", "xlsx"]

# The LEIA-ME as blocks (kind, text): the text file wraps and joins them, the .xlsx writes one row per block.
#   title (underlined in the text file) · plain (a line as it is) · para (wrapped text) · heading
#   bullet (wrapped, `- `) · blank
Block = tuple[str, str]


def _readme_blocks(title: str, file_name: str, rows: int, d: IndicatorDef, body: list[Block],
                   sources: list[SourceLoad], now: datetime | None, fmt: Format) -> list[Block]:
    stamp = (now or datetime.now(timezone.utc)).astimezone(_BRT).strftime("%d/%m/%Y %H:%M (horário de Brasília)")
    return [
        ("title", "COTAGRAPH · LEIA-ME"), ("blank", ""), ("plain", title), ("blank", ""),
        ("plain", f"Arquivo: {file_name}"), ("plain", f"Linhas de dados: {rows}"), ("plain", f"Gerado em: {stamp}"),
        ("blank", ""),
        ("heading", "INDICADOR"), ("para", f"{d.title} ({d.code})"), ("blank", ""),
        ("heading", "REGRA"), ("para", d.formula),
        *[("bullet", _threshold(t)) for t in d.thresholds],
        ("para", f"Agrupamento: {d.grain}. Ordenação: {d.ranked_by}."), ("blank", ""),
        *body,
        ("heading", "FONTES E DATAS DE CARGA"), *[("bullet", item) for item in _source_items(sources)], ("blank", ""),
        ("heading", "COMO ABRIR"), *[("bullet", item) for item in _HOW_TO_OPEN[fmt]], ("blank", ""),
        ("heading", "AVISO LEGAL"), ("para", DISCLAIMER_PT), ("blank", ""),
    ]


def render_text(blocks: list[Block]) -> str:
    """The LEIA-ME text file: BOM, CRLF line ends, paragraphs wrapped at 100 columns."""
    lines: list[str] = []
    for kind, text_ in blocks:
        if kind == "title":
            lines += [text_, "=" * len(text_)]
        elif kind == "para":
            lines += _wrap(text_)
        elif kind == "bullet":
            lines += textwrap.wrap(text_, _WIDTH, initial_indent="- ", subsequent_indent="  ")
        else:                                           # plain, heading, blank
            lines.append(text_)
    return "﻿" + "\r\n".join(lines)


def list_readme_blocks(export: ListExport, fmt: Format = "csv", now: datetime | None = None) -> list[Block]:
    filters = filter_pairs(export.definition, export.filters)
    body: list[Block] = [
        ("heading", "FILTROS"),
        *([("bullet", f"{k}: {v}") for k, v in filters] if filters
          else [("plain", "Nenhum: todas as linhas do indicador.")]),
        ("blank", ""),
    ]
    return _readme_blocks("Lista de um indicador do Cotagraph", f"{list_stem(export, now)}.{fmt}", len(export.rows),
                          export.definition, body, export.sources, now, fmt)


def evidence_readme_blocks(export: EvidenceExport, fmt: Format = "csv", now: datetime | None = None) -> list[Block]:
    r = export.row
    subject = [f"Entidades: {'; '.join(e.supplier.name for e in r.entities)}" if r.entities
               else f"Fornecedor ou beneficiário: {r.supplier.name}"]
    if r.entities and r.payer:
        subject.append(f"Parlamentar: {r.payer.name}")
    elif r.payers:
        subject.append("Parlamentares: " + "; ".join(p.name for p in r.payers))
    elif r.payer:
        subject.append(f"Autor: {r.payer.name}")
    if r.year is not None:
        subject.append(f"Ano: {r.year}")
    subject.append(f"Valor total do indicador nesta linha: {brl(r.total_brl)}")
    body: list[Block] = [
        ("heading", "LINHA DO INDICADOR"), *[("bullet", item) for item in subject], ("blank", ""),
        ("heading", "O QUE O ARQUIVO CONTÉM"),
        ("para", "Os pagamentos e despesas que somam o valor da linha, cada um com o arquivo de origem e o "
                 "identificador da linha nessa fonte. Beneficiários e autores que não podem ser nomeados aparecem "
                 "com um rótulo neutro e sem identificador."),
        ("blank", ""),
    ]
    return _readme_blocks("Evidências de uma linha de indicador do Cotagraph",
                          f"{evidence_stem(export, now)}.{fmt}", len(export.evidence), export.definition, body,
                          export.sources, now, fmt)


def list_readme(export: ListExport, now: datetime | None = None) -> str:
    return render_text(list_readme_blocks(export, "csv", now))


def evidence_readme(export: EvidenceExport, now: datetime | None = None) -> str:
    return render_text(evidence_readme_blocks(export, "csv", now))
