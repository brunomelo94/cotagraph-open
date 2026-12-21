"""Receita Federal CNPJ open-data release: pure readers for its header-less CSV members (no I/O but the ZIP).

The monthly release ("Dados Abertos do CNPJ", ADR-028) is split into ten ZIPs per table. Each ZIP holds one
member: `;`-separated, every field quoted (an embedded quote is doubled), latin-1, no header, one record per line
**except that a quoted field may itself contain line breaks** (verified on 2026-11-12: an address in Estabelecimentos0
broke over two physical lines), so a record is "the physical lines up to the one that closes every quote". Layouts (verified on
2026-11-11 against the live 2026-10 release; the column order is the RFB's, the names are ours):

- Empresas (7): cnpj_basico, razao_social, natureza_juridica, qualificacao_responsavel, capital_social
  (decimal comma), porte, ente_federativo_responsavel.
- Estabelecimentos (30): cnpj_basico, cnpj_ordem, cnpj_dv, identificador_matriz_filial (1 matriz / 2 filial),
  nome_fantasia, situacao_cadastral, data_situacao_cadastral, motivo_situacao_cadastral, cidade_exterior,
  pais, data_inicio_atividade, cnae_fiscal_principal, cnae_fiscal_secundaria (comma list), tipo_logradouro,
  logradouro, numero, complemento, bairro, cep, uf, municipio, ddd/telefone x2, ddd/fax, correio_eletronico,
  situacao_especial, data_situacao_especial.
- Socios (11): cnpj_basico, identificador_de_socio (1 PJ / 2 PF / 3 estrangeiro), nome_socio,
  cnpj_cpf_do_socio (PF: the RFB mask `***123456**`; PJ: the 8-digit CNPJ root), qualificacao_do_socio,
  data_entrada_sociedade, pais, representante_legal (masked CPF), nome_do_representante,
  qualificacao_do_representante, faixa_etaria.
- Lookups (2): code, description (Cnaes, Naturezas, Qualificacoes, Motivos, Municipios).

Data minimisation (ADR-028): addresses, phones, e-mail, trade name, the legal representative and the age
bracket are never parsed into the row objects, so they cannot leak into a table. The reader streams: every
record is checked for the quoted layout (a cheap prefix test), only wanted records (and every record joined from
more than one physical line) are split with `csv`, so
60-70 M establishment records cost a prefix slice and a quote count each. Records are re-assembled from physical
lines by quote parity (an even number of `"` closes the record; a doubled quote counts twice and leaves the parity
alone), never by reading ahead more than MAX_RECORD_LINES. A layout change (a record that does not start with a
quoted root once assembled, a wrong column count, a quote that never closes) raises RfbFormatError instead of
silently keeping nothing.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from pipelines.normalize import normalize_civil_name, parse_brl_comma, strip_accents

EMPRESAS_COLUMNS = 7
ESTABELECIMENTOS_COLUMNS = 30
SOCIOS_COLUMNS = 11
LOOKUP_COLUMNS = 2
LOOKUP_KINDS = {"Cnaes": "cnae", "Naturezas": "natureza", "Qualificacoes": "qualificacao",
                "Motivos": "motivo", "Municipios": "municipio"}
HEADQUARTERS_INDICATOR = "1"   # identificador_matriz_filial: '1' = matriz (head office), '2' = filial (branch)
MIN_DATE_YEAR, MAX_DATE_YEAR = 1900, 2100
MAX_RECORD_LINES = 50          # a quoted field never spans more physical lines than this (an address spans 2-3); beyond it the quote is damaged

# Enumerations of the RFB layout (stored as code + label; unknown codes keep the code and a NULL label).
REGISTRATION_STATUS = {"01": "Nula", "02": "Ativa", "03": "Suspensa", "04": "Inapta", "08": "Baixada"}
COMPANY_SIZE = {"00": "Não informado", "01": "Microempresa", "03": "Empresa de pequeno porte", "05": "Demais"}
PARTNER_KINDS = {"1": "legal_entity", "2": "natural_person", "3": "foreign"}

_CPF_MASK = re.compile(r"\*\*\*[0-9]{6}\*\*")
_CNPJ_DOCUMENT = re.compile(r"[0-9]{8}|[0-9]{14}")
# Exact latin-1 accent/case fold table (matches strip_accents(s).upper() for every latin-1 string, at C speed).
_LATIN1_FOLD = str.maketrans({i: strip_accents(chr(i)).upper() for i in range(256)})


class RfbFormatError(Exception):
    """A release file does not follow the documented layout (the RFB changed it, or the file is damaged)."""


@dataclass
class RowCounter:
    """Records (a record with a line break inside a quoted field counts once) read from one or more members, kept or not
    (reconciliation stats)."""
    rows: int = 0


@dataclass(frozen=True)
class CompanyRow:
    cnpj_basico: str
    legal_name: str
    legal_nature_code: str | None
    share_capital: Decimal | None
    size_code: str | None
    line_key: str


@dataclass(frozen=True)
class EstablishmentRow:
    cnpj: str
    cnpj_basico: str
    is_headquarters: bool | None
    status_code: str | None
    status_date: date | None
    opening_date: date | None
    cnae_main_code: str | None
    cnae_secondary_codes: list[str] = field(default_factory=list)
    uf: str | None = None
    municipality_code: str | None = None
    line_key: str = ""


@dataclass(frozen=True)
class PartnerRow:
    cnpj_basico: str
    kind: str
    name: str
    document: str
    qualification_code: str | None
    entry_date: date | None
    line_key: str


def parse_rfb_date(raw: str | None) -> date | None:
    """`yyyymmdd` -> date. None for blank, '0', '00000000', impossible dates and years outside 1900-2100."""
    text = (raw or "").strip()
    if len(text) != 8 or not text.isdigit():
        return None
    try:
        parsed = date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError:
        return None
    return parsed if MIN_DATE_YEAR <= parsed.year <= MAX_DATE_YEAR else None


def parse_capital(raw: str | None) -> Decimal | None:
    """Decimal-comma share capital ('150000,50') quantized to cents; None when blank."""
    try:
        return parse_brl_comma(raw)
    except ValueError as exc:
        raise RfbFormatError(f"unparseable capital_social: {raw!r}") from exc


def sanitize_partner_document(kind: str, raw: str | None) -> tuple[str | None, bool]:
    """(value to store, rejected). A natural person's / foreign partner's document is kept only as the RFB's
    own mask `***123456**`; a legal entity's only as a CNPJ root (8 digits) or a full CNPJ (14). Anything
    else (a full CPF, a formatted CPF, a malformed value) is dropped and reported as rejected; blank is
    not a rejection."""
    text = (raw or "").strip()
    if not text:
        return None, False
    ok = _CNPJ_DOCUMENT.fullmatch(text) if kind == "legal_entity" else _CPF_MASK.fullmatch(text)
    return (text, False) if ok else (None, True)


def split_line(line: str, columns: int, member: str, number: int) -> list[str]:
    """One quoted `;` record split into exactly `columns` stripped fields, else RfbFormatError('layout')."""
    if not line.startswith('"'):
        raise RfbFormatError(f"{member} line {number}: layout changed (fields are no longer quoted): {line[:40]!r}")
    try:
        fields = next(csv.reader([line], delimiter=";", quotechar='"'))
    except csv.Error as exc:
        raise RfbFormatError(f"{member} line {number}: layout changed ({exc})") from exc
    if len(fields) != columns:
        raise RfbFormatError(f"{member} line {number}: layout changed (expected {columns} columns, got {len(fields)})")
    return [f.strip() for f in fields]


def _iter_physical_lines(zip_path: Path) -> Iterator[tuple[str, int, str]]:
    """(member name, 1-based physical line number, line WITH its terminator) of every member of the ZIP, streamed
    (never extracted), decoded as latin-1, line endings untouched."""
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            with zf.open(info) as raw:
                text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
                for number, line in enumerate(text, 1):
                    yield info.filename, number, line


def iter_member_lines(zip_path: Path) -> Iterator[tuple[str, int, str, bool]]:
    """(member name, 1-based number of the record's FIRST physical line, record without its final newline, whether it
    was joined from more than one physical line) for every record of every member. A quoted field may hold line breaks, so physical lines are joined (keeping their own
    terminators) until the quotes balance; blank lines between records are skipped. A quote still open at the end of
    the member, or after MAX_RECORD_LINES physical lines, is a RfbFormatError (damaged file or changed layout)."""
    pending: list[str] = []
    open_quotes = start = 0                 # quote characters seen in `pending`; first physical line of the record
    current = ""

    def unterminated(why: str) -> RfbFormatError:
        return RfbFormatError(f"{current} line {start}: layout changed (unterminated quoted field {why}): {pending[0][:40]!r}")

    for member, number, line in _iter_physical_lines(zip_path):
        if pending and member != current:
            raise unterminated("at the end of the member")
        quotes = line.count('"')
        if not pending:
            if quotes % 2 == 0:
                if line.strip("\r\n"):                       # the overwhelmingly common case: one physical line
                    yield member, number, line.rstrip("\r\n"), False
                continue
            start, current, open_quotes = number, member, 0
        pending.append(line)
        open_quotes += quotes
        if open_quotes % 2 == 0:
            yield member, start, "".join(pending).rstrip("\r\n"), len(pending) > 1
            pending = []
        elif len(pending) > MAX_RECORD_LINES:
            raise unterminated(f"after {MAX_RECORD_LINES} lines")
    if pending:
        raise unterminated("at the end of the member")


def _prefix_ok(line: str) -> bool:
    return len(line) > 10 and line[0] == '"' and line[9] == '"'


def _scan(zip_path: Path, columns: int, counter: RowCounter | None) -> Iterator[tuple[str, str, int, str]]:
    """(root, member, number, record) for each record; the first record of every member and every record joined from
    several physical lines are fully validated (a stray quote cannot swallow the records after it), and any record that
    does not start with a quoted 8-digit root fails (the cheap per-record layout check)."""
    first_seen: set[str] = set()
    for member, number, line, joined in iter_member_lines(zip_path):
        if joined or member not in first_seen:
            first_seen.add(member)
            split_line(line, columns, member, number)
        if not _prefix_ok(line):
            raise RfbFormatError(f"{member} line {number}: layout changed (no quoted cnpj_basico): {line[:40]!r}")
        if counter is not None:
            counter.rows += 1
        yield line[1:9], member, number, line


def parse_company(fields: list[str]) -> CompanyRow:
    return CompanyRow(
        cnpj_basico=fields[0], legal_name=fields[1], legal_nature_code=fields[2] or None,
        share_capital=parse_capital(fields[4]), size_code=fields[5] or None, line_key="\x1f".join(fields))


def parse_establishment(fields: list[str]) -> EstablishmentRow:
    basico, order, dv = fields[0], fields[1], fields[2]
    matriz = fields[3]
    return EstablishmentRow(
        cnpj=f"{basico}{order}{dv}", cnpj_basico=basico,
        is_headquarters={"1": True, "2": False}.get(matriz),
        status_code=fields[5] or None, status_date=parse_rfb_date(fields[6]),
        opening_date=parse_rfb_date(fields[10]), cnae_main_code=fields[11] or None,
        cnae_secondary_codes=[c.strip() for c in fields[12].split(",") if c.strip()],
        uf=fields[19] or None, municipality_code=fields[20] or None,
        # the whole line (address, phones, e-mail) is hashed for provenance and never stored
        line_key="\x1f".join(fields))


def parse_partner(fields: list[str]) -> PartnerRow:
    kind = PARTNER_KINDS.get(fields[1])
    if kind is None:
        raise RfbFormatError(f"unknown identificador_de_socio {fields[1]!r} (layout changed?)")
    return PartnerRow(
        cnpj_basico=fields[0], kind=kind, name=fields[2], document=fields[3],
        qualification_code=fields[4] or None, entry_date=parse_rfb_date(fields[5]),
        line_key="\x1f".join(fields[:6]))


def iter_companies(zip_path: Path, roots: Iterable[str], counter: RowCounter | None = None) -> Iterator[CompanyRow]:
    wanted = frozenset(roots)
    for root, member, number, line in _scan(zip_path, EMPRESAS_COLUMNS, counter):
        if root in wanted:
            yield parse_company(split_line(line, EMPRESAS_COLUMNS, member, number))


def _prepare_name_queries(queries: Sequence[str]) -> list[tuple[str, frozenset[str]]]:
    prepared: list[tuple[str, frozenset[str]]] = []
    for raw in queries:
        norm = normalize_civil_name(raw)
        if not norm:
            raise ValueError(f"name query must contain letters or digits: {raw!r}")
        prepared.append((norm, frozenset(norm.split())))
    if not prepared:
        raise ValueError("at least one name query is required")
    return prepared


def iter_companies_by_name(zip_path: Path, queries: Sequence[str],
                           counter: RowCounter | None = None) -> Iterator[CompanyRow]:
    """Stream Empresas keeping rows whose legal_name matches any query (case/accent/punctuation-insensitive
    substring or token-subset match). Uses a latin-1 translation pre-filter before splitting CSV fields."""
    prepared = _prepare_name_queries(queries)
    for _, member, number, line in _scan(zip_path, EMPRESAS_COLUMNS, counter):
        folded = line.translate(_LATIN1_FOLD)
        if not any(all(tok in folded for tok in tokens) for _, tokens in prepared):
            continue
        fields = split_line(line, EMPRESAS_COLUMNS, member, number)
        norm_name = normalize_civil_name(fields[1])
        name_tokens = frozenset(norm_name.split())
        if any(norm_q in norm_name or tokens_q <= name_tokens for norm_q, tokens_q in prepared):
            yield parse_company(fields)


def iter_establishments(zip_path: Path, roots: Iterable[str], cnpjs: Iterable[str],
                        counter: RowCounter | None = None) -> Iterator[EstablishmentRow]:
    """The supplier's own establishment (full 14 digits in `cnpjs`) plus the head office
    (identificador_matriz_filial == '1') of every wanted root: the loader uses the head office's opening date for
    a branch supplier while keeping establishment-level status, activity and location from its own CNPJ (ADR-028,
    ADR-030)."""
    wanted_roots, wanted_cnpjs = frozenset(roots), frozenset(cnpjs)
    for root, member, number, line in _scan(zip_path, ESTABELECIMENTOS_COLUMNS, counter):
        if root not in wanted_roots:
            continue
        fields = split_line(line, ESTABELECIMENTOS_COLUMNS, member, number)
        if fields[3] == HEADQUARTERS_INDICATOR or f"{fields[0]}{fields[1]}{fields[2]}" in wanted_cnpjs:
            yield parse_establishment(fields)


def iter_establishments_for_roots(zip_path: Path, roots: Iterable[str],
                                  counter: RowCounter | None = None) -> Iterator[EstablishmentRow]:
    """Every establishment (headquarters and branches) of each wanted 8-digit root (for read-only candidate lookup)."""
    wanted_roots = frozenset(roots)
    for root, member, number, line in _scan(zip_path, ESTABELECIMENTOS_COLUMNS, counter):
        if root in wanted_roots:
            yield parse_establishment(split_line(line, ESTABELECIMENTOS_COLUMNS, member, number))


def iter_partners(zip_path: Path, roots: Iterable[str], counter: RowCounter | None = None) -> Iterator[PartnerRow]:
    wanted = frozenset(roots)
    for root, member, number, line in _scan(zip_path, SOCIOS_COLUMNS, counter):
        if root in wanted:
            yield parse_partner(split_line(line, SOCIOS_COLUMNS, member, number))


def read_lookup(zip_path: Path) -> dict[str, str]:
    """code -> description of a lookup ZIP (tiny; fully read)."""
    out: dict[str, str] = {}
    for member, number, line, _ in iter_member_lines(zip_path):
        if line:
            code, label = split_line(line, LOOKUP_COLUMNS, member, number)
            out[code] = label
    return out
