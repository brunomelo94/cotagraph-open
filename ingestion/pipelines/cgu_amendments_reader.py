"""Reader for the CGU 'Emendas Parlamentares' single ZIP (pure: no database, no network).

EmendasParlamentares.zip holds three CSVs, latin-1, ';'-separated, every field quoted, money in
decimal-comma reais. This module streams EmendasParlamentares_PorFavorecido.csv (one row = one
payment of an emenda to a favorecido in a month; the loader's fact table) and reads the
function / subfunction / locality of each emenda from EmendasParlamentares.csv. The convênios
CSV (EmendasParlamentares_Convenios.csv, ADR-023) measures agreement values - a different money
concept from a payment - and is streamed by iter_convenio_rows; it has no convenente CNPJ.
Values go through normalize.parse_brl_comma, never parse_amount (dot-decimal).
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from pipelines.normalize import csv_line_key, parse_brl_comma, strip_accents

CGU_ZIP_URL = (
    "https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/"
    "emendas-parlamentares/EmendasParlamentares.zip"
)
PAYMENTS_CSV = "EmendasParlamentares_PorFavorecido.csv"
AMENDMENTS_CSV = "EmendasParlamentares.csv"
CONVENIOS_CSV = "EmendasParlamentares_Convenios.csv"
ENCODING = "latin-1"
PAYMENT_COLUMNS = (
    "Código da Emenda", "Código do Autor da Emenda", "Nome do Autor da Emenda", "Número da emenda",
    "Tipo de Emenda", "Ano/Mês", "Código do Favorecido", "Favorecido", "Natureza Jurídica",
    "Tipo Favorecido", "UF Favorecido", "Município Favorecido", "Valor Recebido",
)
AMENDMENT_COLUMNS = (
    "Código da Emenda", "Localidade de aplicação do recurso", "Nome Função", "Nome Subfunção", "Valor Pago",
)
CONVENIO_COLUMNS = (
    "Código da Emenda", "Código Função", "Nome Função", "Código Subfunção", "Nome Subfunção",
    "Localidade do gasto", "Tipo de Emenda", "Data Publicação Convênio", "Convenente", "Objeto Convênio",
    "Número Convênio", "Valor Convênio",
)
# CGU 'Tipo de Emenda' (accent-free, upper) -> amendment.type
TYPE_SLUGS = {
    "EMENDA INDIVIDUAL - TRANSFERENCIAS COM FINALIDADE DEFINIDA": "finalidade_definida",
    "EMENDA INDIVIDUAL - TRANSFERENCIAS ESPECIAIS": "transferencia_especial",
    "EMENDA DE BANCADA": "bancada",
    "EMENDA DE COMISSAO": "comissao",
    "EMENDA DE RELATOR": "relator",
}
_NO_VALUE = frozenset({"", "-1", "S/I", "SEM INFORMACAO"})
_AMENDMENT_CODE = re.compile(r"\d{12}")
_YEAR_MONTH = re.compile(r"(\d{4})(\d{2})")
_UF = re.compile(r"[A-Z]{2}")
_BR_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


class CguFormatError(ValueError):
    """The CGU file does not look like the documented format (header, type, month, value)."""


def _fold(raw: str | None) -> str:
    return strip_accents((raw or "").strip()).upper()


def optional_text(raw: str | None) -> str | None:
    """Stripped text; None for the CGU placeholders '', '-1', 'S/I' and 'Sem informação'."""
    text = (raw or "").strip()
    return None if _fold(text) in _NO_VALUE else text


def type_slug(raw: str) -> str:
    slug = TYPE_SLUGS.get(_fold(raw))
    if slug is None:
        raise CguFormatError(f"unknown Tipo de Emenda: {raw!r}")
    return slug


def parse_year_month(raw: str) -> date:
    match = _YEAR_MONTH.fullmatch((raw or "").strip())
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise CguFormatError(f"invalid Ano/Mês: {raw!r}")
    return date(int(match.group(1)), int(match.group(2)), 1)


def parse_br_date(raw: str | None) -> date | None:
    """'dd/mm/yyyy' -> date; None for blank or a CGU placeholder; CguFormatError for anything else."""
    text = (raw or "").strip()
    if _fold(text) in _NO_VALUE:
        return None
    match = _BR_DATE.fullmatch(text)
    if not match:
        raise CguFormatError(f"invalid dd/mm/yyyy date: {raw!r}")
    try:
        return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    except ValueError as exc:
        raise CguFormatError(f"invalid dd/mm/yyyy date: {raw!r}") from exc


@dataclass(frozen=True)
class PaymentRow:
    """One PorFavorecido line. beneficiary_code/beneficiary_name may hold a masked CPF and a
    person's name: they are classified in memory and never stored for individuals."""
    line_key: str
    amendment_code: str | None   # None for 'Sem informação'
    author_code: str
    author_name: str
    number: str | None
    type: str
    payment_month: date
    beneficiary_code: str
    beneficiary_name: str
    legal_nature: str | None
    beneficiary_type: str | None
    uf: str | None
    municipality: str | None
    value: Decimal

    @property
    def amendment_year(self) -> int:
        """Emenda year: digits 1-4 of the code; the payment year when the code is unknown."""
        return int(self.amendment_code[:4]) if self.amendment_code else self.payment_month.year


def parse_payment_row(raw: dict[str, str | None], fieldnames: list[str], line_no: int = 0) -> PaymentRow:
    value = parse_brl_comma(raw["Valor Recebido"])
    if value is None:
        raise CguFormatError(f"line {line_no}: blank Valor Recebido")
    code = (raw["Código da Emenda"] or "").strip()
    amendment_code = None if _fold(code) == "SEM INFORMACAO" else code
    if amendment_code is not None and not _AMENDMENT_CODE.fullmatch(amendment_code):
        raise CguFormatError(f"line {line_no}: unexpected Código da Emenda {code!r}")
    author_code = (raw["Código do Autor da Emenda"] or "").strip()
    if not author_code:
        raise CguFormatError(f"line {line_no}: blank Código do Autor da Emenda")
    uf = (raw["UF Favorecido"] or "").strip().upper()
    return PaymentRow(
        line_key=csv_line_key(raw, fieldnames),
        amendment_code=amendment_code,
        author_code=author_code,
        author_name=" ".join((raw["Nome do Autor da Emenda"] or "").split()),
        number=optional_text(raw["Número da emenda"]),
        type=type_slug(raw["Tipo de Emenda"] or ""),
        payment_month=parse_year_month(raw["Ano/Mês"] or ""),
        beneficiary_code=(raw["Código do Favorecido"] or "").strip(),
        beneficiary_name=(raw["Favorecido"] or "").strip(),
        legal_nature=optional_text(raw["Natureza Jurídica"]),
        beneficiary_type=optional_text(raw["Tipo Favorecido"]),
        uf=uf if _UF.fullmatch(uf) else None,
        municipality=optional_text(raw["Município Favorecido"]),
        value=value,
    )


def _open_member(zf: zipfile.ZipFile, member: str, required: tuple[str, ...], *, exact: bool) -> csv.DictReader:
    reader = csv.DictReader(io.TextIOWrapper(zf.open(member), encoding=ENCODING, newline=""), delimiter=";")
    header = list(reader.fieldnames or [])
    if (exact and header != list(required)) or (not exact and not set(required) <= set(header)):
        raise CguFormatError(f"{member}: unexpected header {header}")
    return reader


def iter_payment_rows(zip_path: Path, *, years: set[int] | None = None) -> Iterator[PaymentRow]:
    """Stream the PorFavorecido rows (file order); `years` keeps only those payment years."""
    with zipfile.ZipFile(zip_path) as zf:
        reader = _open_member(zf, PAYMENTS_CSV, PAYMENT_COLUMNS, exact=True)
        fieldnames = list(reader.fieldnames or [])
        for line_no, raw in enumerate(reader, start=2):
            if years is not None and parse_year_month(raw["Ano/Mês"] or "").year not in years:
                continue
            yield parse_payment_row(raw, fieldnames, line_no)


@dataclass(frozen=True)
class AmendmentAttributes:
    function: str | None
    subfunction: str | None
    locality: str | None
    source_rows: int


def read_amendment_attributes(zip_path: Path) -> dict[str, AmendmentAttributes]:
    """Per 12-digit emenda code, the attributes of its EmendasParlamentares.csv row with the largest
    'Valor Pago' (first in file on ties); source_rows counts the code's rows (localizador/PO)."""
    best: dict[str, tuple[Decimal, AmendmentAttributes]] = {}
    counts: dict[str, int] = {}
    with zipfile.ZipFile(zip_path) as zf:
        reader = _open_member(zf, AMENDMENTS_CSV, AMENDMENT_COLUMNS, exact=False)
        for raw in reader:
            code = (raw["Código da Emenda"] or "").strip()
            if not _AMENDMENT_CODE.fullmatch(code):
                continue
            counts[code] = counts.get(code, 0) + 1
            paid = parse_brl_comma(raw["Valor Pago"]) or Decimal("0")
            if code not in best or paid > best[code][0]:
                best[code] = (paid, AmendmentAttributes(
                    optional_text(raw["Nome Função"]), optional_text(raw["Nome Subfunção"]),
                    optional_text(raw["Localidade de aplicação do recurso"]), 0))
    return {code: AmendmentAttributes(a.function, a.subfunction, a.locality, counts[code])
            for code, (_paid, a) in best.items()}


@dataclass(frozen=True)
class ConvenioRow:
    """One line of the convênios CSV. value is the agreement value ("Valor Convênio"), not a payment."""
    line_key: str
    amendment_code: str | None       # None for 'Sem informação': the file has no author code to derive one
    type: str
    convenente_name: str
    convenio_number: str             # 6 characters as published; some are not purely numeric
    object_description: str | None
    function: str | None
    subfunction: str | None
    locality: str | None
    published_date: date | None
    value: Decimal


def parse_convenio_row(raw: dict[str, str | None], fieldnames: list[str], line_no: int = 0) -> ConvenioRow:
    value = parse_brl_comma(raw["Valor Convênio"])
    if value is None:
        raise CguFormatError(f"line {line_no}: blank Valor Convênio")
    code = (raw["Código da Emenda"] or "").strip()
    amendment_code = None if _fold(code) == "SEM INFORMACAO" else code
    if amendment_code is not None and not _AMENDMENT_CODE.fullmatch(amendment_code):
        raise CguFormatError(f"line {line_no}: unexpected Código da Emenda {code!r}")
    number = (raw["Número Convênio"] or "").strip()
    if not number:
        raise CguFormatError(f"line {line_no}: blank Número Convênio")
    name = " ".join((raw["Convenente"] or "").split())
    if not name:
        raise CguFormatError(f"line {line_no}: blank Convenente")
    objective = " ".join((raw["Objeto Convênio"] or "").split())
    return ConvenioRow(
        line_key=csv_line_key(raw, fieldnames),
        amendment_code=amendment_code,
        type=type_slug(raw["Tipo de Emenda"] or ""),
        convenente_name=name,
        convenio_number=number,
        object_description=optional_text(objective),
        function=optional_text(raw["Nome Função"]),
        subfunction=optional_text(raw["Nome Subfunção"]),
        locality=optional_text(raw["Localidade do gasto"]),
        published_date=parse_br_date(raw["Data Publicação Convênio"]),
        value=value,
    )


def iter_convenio_rows(zip_path: Path) -> Iterator[ConvenioRow]:
    """Stream EmendasParlamentares_Convenios.csv in file order (exact 12-column header)."""
    with zipfile.ZipFile(zip_path) as zf:
        reader = _open_member(zf, CONVENIOS_CSV, CONVENIO_COLUMNS, exact=True)
        fieldnames = list(reader.fieldnames or [])
        for line_no, raw in enumerate(reader, start=2):
            yield parse_convenio_row(raw, fieldnames, line_no)
