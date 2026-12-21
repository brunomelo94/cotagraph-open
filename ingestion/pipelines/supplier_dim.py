"""Supplier dimension (ADR-019, ADR-021): classify raw supplier fields, upsert supplier rows, keep names clean.

Classification order: valid CNPJ (company / public entity) -> 11-digit CPF (anonymous
individual aggregate, nothing about the person is stored) -> airline without CNPJ on
passage categories (keyed by airline) -> unidentified bucket (seeded by migration 009).
Amendment favorecidos (CGU) use classify_beneficiary / assign_beneficiary_ids: the CGU legal
nature decides company vs public entity, masked CPFs aggregate per author."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import case, func, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from pipelines.common import validate_cnpj
from pipelines.normalize import clean_supplier_name, strip_accents
from pipelines.v2_schema import supplier

UNIDENTIFIED_KEY = "unidentified"
UNIDENTIFIED_NAME = "SEM IDENTIFICAÇÃO"
INDIVIDUAL_NAME = "PESSOAS FÍSICAS (AGREGADO)"
NAMED_KINDS = frozenset({"company", "public_entity", "airline_no_cnpj"})

# (regex on the accent-free cleaned name, airline key). Quality audit §4: TAM/LATAM, GOL, AZUL.
DEFAULT_AIRLINES: tuple[tuple[str, str], ...] = (
    (r"\b(LATAM|TAM)\b", "LATAM"),
    (r"\bGOL\b", "GOL"),
    (r"\bAZUL\b", "AZUL"),
    (r"\b(VOEPASS|PASSAREDO)\b", "VOEPASS"),
    (r"\bAVIANCA\b", "AVIANCA"),
)
KNOWN_PUBLIC_CNPJS: dict[str, str] = {
    "00000000000191": "intermediário de pagamento (Banco do Brasil)",
    "00360305000104": "Caixa Econômica Federal",
    "34028316000103": "Correios",
}
_PUBLIC_NAME = re.compile(
    r"^(MUNICIPIO|PREFEITURA|CAMARA MUNICIPAL|ESTADO D[EOA]|GOVERNO D[EOA]|SECRETARIA|"
    r"ASSEMBLEIA LEGISLATIVA|TRIBUNAL|MINISTERIO|UNIVERSIDADE FEDERAL|INSTITUTO FEDERAL|"
    r"FUNDO (MUNICIPAL|ESTADUAL|NACIONAL)|EMPRESA BRASILEIRA DE CORREIOS|"
    r"CAIXA ECONOMICA FEDERAL|BANCO DO BRASIL)\b"
)


@dataclass(frozen=True)
class SupplierKey:
    kind: str
    natural_key: str | None      # None only for individual_aggregate until the payer is known
    cnpj: str | None = None
    name: str | None = None      # cleaned display name; None when no name may be stored
    note: str | None = None


UNIDENTIFIED = SupplierKey("unidentified", UNIDENTIFIED_KEY)
INDIVIDUAL = SupplierKey("individual_aggregate", None)


def _is_passage(category: str | None) -> bool:
    return "PASSAGE" in strip_accents(category or "").upper()


def classify_supplier(doc_raw: object, name_raw: str | None, category: str | None,
                      airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> SupplierKey:
    digits = "".join(ch for ch in str(doc_raw or "") if ch.isdigit())
    name = clean_supplier_name(name_raw)
    folded = strip_accents(name)
    if len(digits) == 14:
        cnpj = validate_cnpj(digits)
        if cnpj and cnpj != "00000000000000":
            note = KNOWN_PUBLIC_CNPJS.get(cnpj)
            public = note is not None or bool(_PUBLIC_NAME.match(folded))
            return SupplierKey("public_entity" if public else "company", f"cnpj:{cnpj}", cnpj, name or cnpj, note)
    if len(digits) == 11 and digits != "0" * 11:
        return INDIVIDUAL
    if _is_passage(category):
        for pattern, key in airlines:
            if re.search(pattern, folded):
                return SupplierKey("airline_no_cnpj", f"airline:{key}", None, name or key)
    return UNIDENTIFIED


_ALPHANUMERIC_CNPJ = re.compile(r"^(?=.*[A-Z])[0-9A-Z]{12}[0-9]{2}$")


def is_alphanumeric_cnpj(doc_raw: object) -> bool:
    """True for a document field that holds an alphanumeric CNPJ (Receita Federal IN 2.229, companies
    registered from July 2026: 12 letters/digits plus 2 numeric check digits). `classify_supplier`
    keeps only digits, so such a code is classified `unidentified` today; loaders count the rows
    (`alphanumeric_cnpj_rows`) so the first occurrence is visible before the schema (`supplier.cnpj`
    is `CHAR(14)` with `^[0-9]{14}$`) has to change."""
    code = re.sub(r"[.\-/\s]", "", str(doc_raw or "")).upper()
    return bool(_ALPHANUMERIC_CNPJ.match(code))


def payer_individual_key(mandate_id: int | None, holder_label: str | None) -> str:
    if mandate_id is not None:
        return f"individual:mandate:{mandate_id}"
    if holder_label is not None:
        return f"individual:holder:{holder_label}"
    raise ValueError("payer_individual_key requires either mandate_id or holder_label")


def assign_supplier_ids(conn: Connection, rows: list[dict]) -> None:
    """Upsert the suppliers of staged rows; set supplier_id / supplier_name, drop '_supplier'."""
    specs: dict[str, dict] = {}
    for row in rows:
        key: SupplierKey = row["_supplier"]
        natural = key.natural_key or payer_individual_key(row["mandate_id"], row["holder_label"])
        row["_natural_key"] = natural
        if natural not in specs:
            individual = key.kind == "individual_aggregate"
            specs[natural] = {
                "natural_key": natural, "kind": key.kind, "cnpj": key.cnpj,
                "canonical_name": key.name or (INDIVIDUAL_NAME if individual else UNIDENTIFIED_NAME),
                "mandate_id": row["mandate_id"] if individual else None, "note": key.note,
            }
    ids: dict[str, int] = {}
    if specs:
        conn.execute(pg_insert(supplier).on_conflict_do_nothing(index_elements=["natural_key"]), list(specs.values()))
        ids = dict(conn.execute(
            text("SELECT natural_key, id FROM supplier WHERE natural_key = ANY(:keys)"), {"keys": list(specs)}
        ).all())
    for row in rows:
        key = row.pop("_supplier")
        row["supplier_id"] = ids[row.pop("_natural_key")]
        row["supplier_name"] = key.name if key.kind in NAMED_KINDS else None


def refresh_supplier_names(conn: Connection, *, house: str, source_file: str) -> int:
    """canonical_name = the cleaned variant with the most net money; aliases = all variants
    (most money first). Recomputed over all quota rows of every supplier this partition touches."""
    return conn.execute(text("""
        WITH touched AS (
            SELECT DISTINCT supplier_id FROM quota_expense WHERE house = :house AND source_file = :source_file
        ), variants AS (
            SELECT q.supplier_id, q.supplier_name AS name, sum(q.net_brl) AS money, count(*) AS n
            FROM quota_expense q JOIN touched t ON t.supplier_id = q.supplier_id
            WHERE q.supplier_name IS NOT NULL
            GROUP BY q.supplier_id, q.supplier_name
        ), ranked AS (
            SELECT supplier_id, array_agg(name ORDER BY money DESC, n DESC, name) AS names
            FROM variants GROUP BY supplier_id
        )
        UPDATE supplier s
        SET canonical_name = r.names[1], aliases = r.names, updated_at = now()
        FROM ranked r
        WHERE s.id = r.supplier_id AND s.kind IN ('company', 'public_entity', 'airline_no_cnpj')
    """), {"house": house, "source_file": source_file}).rowcount

# --- Amendment beneficiaries (CGU favorecidos, ADR-021) -------------------------------------
# CONCLA legal natures of the "Administração Pública" group (accent-free, upper prefixes).
PUBLIC_NATURE_PREFIXES = (
    "ORGAO PUBLICO", "AUTARQUIA", "FUNDACAO PUBLICA", "FUNDO PUBLICO", "CONSORCIO PUBLICO",
    "MUNICIPIO", "ESTADO OU DISTRITO FEDERAL", "UNIAO",
)


def nature_kind(legal_nature: str | None) -> str | None:
    """'public_entity' / 'company' from the CGU 'Natureza Jurídica'; None when absent."""
    folded = strip_accents(legal_nature or "").strip().upper()
    if not folded:
        return None
    return "public_entity" if folded.startswith(PUBLIC_NATURE_PREFIXES) else "company"


@dataclass(frozen=True)
class BeneficiaryKey:
    kind: str
    natural_key: str | None          # None for individual aggregates until the author is known
    cnpj: str | None = None
    name: str | None = None
    note: str | None = None
    legal_nature: str | None = None  # set only when the CGU gives one: then kind is authoritative
    uf: str | None = None
    municipality: str | None = None
    masked: bool = False


def classify_beneficiary(code_raw: str | None, name_raw: str | None, legal_nature: str | None,
                         beneficiary_type: str | None, uf: str | None = None,
                         municipality: str | None = None) -> BeneficiaryKey:
    """CGU favorecido -> supplier key. Masked/plain CPFs -> anonymous per-author aggregate (no
    name, no code kept); valid CNPJ -> company / public_entity with the legal nature deciding
    (known public CNPJs such as Banco do Brasil stay public with their note); anything else
    (UG numbers, generic registrations, '-8') -> the unidentified bucket."""
    code = (code_raw or "").strip()
    folded_type = strip_accents(beneficiary_type or "").upper()
    if code.startswith("*") or folded_type.startswith("PESSOA FISICA") or (len(code) == 11 and code.isdigit()):
        return BeneficiaryKey("individual_aggregate", None, masked=True)
    if len(code) == 14 and code.isdigit():
        cnpj = validate_cnpj(code)
        if cnpj and cnpj != "00000000000000":
            base = classify_supplier(cnpj, name_raw, None)
            by_nature = nature_kind(legal_nature)
            kind = "public_entity" if cnpj in KNOWN_PUBLIC_CNPJS else (by_nature or base.kind)
            return BeneficiaryKey(kind, base.natural_key, cnpj, base.name, base.note,
                                  legal_nature if by_nature else None, uf, municipality)
    return BeneficiaryKey("unidentified", UNIDENTIFIED_KEY)


def assign_beneficiary_ids(conn: Connection, rows: list[dict]) -> None:
    """Upsert the beneficiaries of staged amendment payments and set beneficiary_supplier_id.

    Rows carry '_beneficiary' (BeneficiaryKey) and '_author_id'; both are popped.
    - CNPJ suppliers: inserted with the CGU name; on conflict the CGU legal nature decides kind
      (authoritative over the CEAP name heuristic in either load order), legal_nature / uf /
      municipality take the newest CGU values, canonical_name changes only for suppliers no
      quota row has named (aliases empty: CEAP's most-money name wins), note is kept if set.
    - Masked CPFs: one 'individual:author:<author_id>' aggregate per author, no name or code.
    - Everything else: the seeded 'unidentified' bucket.
    The row with the newest payment_month (first in file order on ties) gives a supplier's attributes.
    """
    specs: dict[str, dict] = {}
    newest: dict[str, object] = {}
    for row in rows:
        key: BeneficiaryKey = row["_beneficiary"]
        natural = key.natural_key or f"individual:author:{row['_author_id']}"
        row["_natural_key"] = natural
        if key.kind == "individual_aggregate":
            canonical = INDIVIDUAL_NAME
        elif key.kind == "unidentified":
            canonical = UNIDENTIFIED_NAME
        else:
            canonical = key.name or key.cnpj
        if natural in newest and row["payment_month"] <= newest[natural]:
            continue
        newest[natural] = row["payment_month"]
        specs[natural] = {
            "natural_key": natural, "kind": key.kind, "cnpj": key.cnpj, "canonical_name": canonical,
            "note": key.note, "legal_nature": key.legal_nature, "uf": key.uf, "municipality": key.municipality,
        }
    named = [s for s in specs.values() if s["cnpj"] is not None]
    others = [s for s in specs.values() if s["cnpj"] is None]
    if named:
        stmt = pg_insert(supplier)
        stmt = stmt.on_conflict_do_update(index_elements=["natural_key"], set_={
            "kind": case((stmt.excluded.legal_nature.is_not(None), stmt.excluded.kind), else_=supplier.c.kind),
            "legal_nature": func.coalesce(stmt.excluded.legal_nature, supplier.c.legal_nature),
            "uf": func.coalesce(stmt.excluded.uf, supplier.c.uf),
            "municipality": func.coalesce(stmt.excluded.municipality, supplier.c.municipality),
            "note": func.coalesce(supplier.c.note, stmt.excluded.note),
            "canonical_name": case((func.cardinality(supplier.c.aliases) == 0, stmt.excluded.canonical_name),
                                   else_=supplier.c.canonical_name),
            "updated_at": func.now(),
        })
        conn.execute(stmt, named)
    if others:
        conn.execute(pg_insert(supplier).on_conflict_do_nothing(index_elements=["natural_key"]), others)
    ids = dict(conn.execute(
        text("SELECT natural_key, id FROM supplier WHERE natural_key = ANY(:keys)"), {"keys": list(specs)}
    ).all()) if specs else {}
    for row in rows:
        row.pop("_beneficiary")
        row.pop("_author_id")
        row["beneficiary_supplier_id"] = ids[row.pop("_natural_key")]


def _convenente_key(name: str | None) -> str:
    """Comparison form of a convenente / supplier name: cleaned, accent-free, upper, one space."""
    return strip_accents(clean_supplier_name(name)).upper()


def match_convenente(beneficiaries: Sequence[tuple[int, str, Sequence[str]]], convenente_name: str) -> int | None:
    """Supplier id of a CGU convênio's convenente, or None (ADR-023).

    The convênios CSV has no CNPJ, so the match is by name and only among `beneficiaries`: the
    (supplier id, canonical name, aliases) of ONE amendment's company / public-entity payees, never
    globally (homonym bodies such as 'FUNDO MUNICIPAL DE SAUDE' exist in every state). Exactly one
    distinct supplier may carry the name; zero or several leave the link empty."""
    wanted = _convenente_key(convenente_name)
    if not wanted:
        return None
    hits = {sid for sid, canonical, aliases in beneficiaries
            if wanted in {_convenente_key(canonical), *(_convenente_key(a) for a in aliases)}}
    return next(iter(hits)) if len(hits) == 1 else None


def prune_orphan_suppliers(conn: Connection, *, key_pattern: str | None = None) -> int:
    """Delete suppliers no fact references any more (left by partition replaces and profile
    switches); the seeded 'unidentified' bucket is always kept. key_pattern (SQL LIKE on
    natural_key) scopes the prune, so tests touch only sentinel rows. Idempotent."""
    return conn.execute(text(
        "DELETE FROM supplier s WHERE s.natural_key <> :unidentified "
        "AND (CAST(:pattern AS text) IS NULL OR s.natural_key LIKE :pattern) "
        "AND NOT EXISTS (SELECT 1 FROM quota_expense q WHERE q.supplier_id = s.id) "
        "AND NOT EXISTS (SELECT 1 FROM amendment_payment p WHERE p.beneficiary_supplier_id = s.id)"
    ), {"unidentified": UNIDENTIFIED_KEY, "pattern": key_pattern}).rowcount
