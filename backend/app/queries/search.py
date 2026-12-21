"""Search context (ADR-006, ADR-014): typed search over payers (people and non-person authors) and
suppliers, ordered by money within type. PostgreSQL `pg_trgm` + `immutable_unaccent`.

The predicates spell the migration-012 index expressions exactly —
`upper(immutable_unaccent(display_name))` on `person_current_mandate` and
`upper(immutable_unaccent(name))` on `supplier_totals` — or they seq-scan. The user's term is
LIKE-escaped by `like_pattern`. Masked individuals and
unidentified suppliers carry no name worth searching and are excluded.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import author_entity_id, person_entity_id, supplier_entity_id
from app.queries.people import PERSON_TOTALS_JOIN, camara_id_sql, photo_url_sql

CNPJ_RE = re.compile(r"^\d{14}$")
LIKE_ESCAPE_CHAR = "\\"

# pt-BR subtitles (UI text): role of the current mandate, kind of a non-person author.
ROLE_LABELS = {"camara": "Deputado(a) federal", "senado": "Senador(a)"}
AUTHOR_KIND_LABELS = {
    "bancada": "Bancada estadual",
    "comissao": "Comissão",
    "relator": "Relator-geral",
    "unknown": "Autor sem informação",
    "person_unresolved": "Autor pendente de identificação",
}


def like_pattern(term: str) -> str:
    """`%term%` with LIKE metacharacters escaped (the escape character itself first)."""
    escaped = term.replace(LIKE_ESCAPE_CHAR, LIKE_ESCAPE_CHAR * 2)
    escaped = escaped.replace("%", f"{LIKE_ESCAPE_CHAR}%").replace("_", f"{LIKE_ESCAPE_CHAR}_")
    return f"%{escaped}%"


def allocate(first: list, second: list, limit: int) -> tuple[list, list]:
    """Split `limit` slots between two money-ordered pools: ceil(limit/2) to the first, the rest to the
    second, then any unused capacity to whichever pool still has matches (in either direction)."""
    half = -(-limit // 2)
    take_a = min(half, len(first))
    take_b = min(limit - half, len(second))
    remaining = limit - take_a - take_b
    extra_a = min(remaining, len(first) - take_a)
    take_a += extra_a
    remaining -= extra_a
    take_b += min(remaining, len(second) - take_b)
    return first[:take_a], second[:take_b]


class SearchItem(BaseModel):
    type: Literal["person", "author", "company", "supplier"]
    entity_id: str
    id: str
    name: str
    subtitle: str
    total_brl: float
    camara_id: int | None = None      # Câmara compatibility id of a person, when one exists
    photo_url: str | None = None      # a person's official photo (ADR-025); null for every other type


class SearchResponse(BaseModel):
    query: str
    items: list[SearchItem]


_PEOPLE = text(f"""
    SELECT m.person_id, m.display_name, m.house, m.party, m.uf,
           {camara_id_sql('m.person_id')} AS camara_id,
           {photo_url_sql('m.person_id', 'm.house')} AS photo_url,
           pt.total_brl
    FROM (
        SELECT c.person_id, c.display_name, c.house, c.party, c.uf
        FROM person_current_mandate c
        WHERE upper(immutable_unaccent(c.display_name)) LIKE upper(immutable_unaccent(:pattern)) ESCAPE '\\'
    ) m
    {PERSON_TOTALS_JOIN.format(p='m.person_id')}
    ORDER BY total_brl DESC, m.display_name, m.person_id
    LIMIT :limit
""")

_AUTHORS = text("""
    SELECT au.id, au.kind, au.display_name, au.uf,
           coalesce((SELECT sum(ap.value_brl) FROM amendment a JOIN amendment_payment ap ON ap.amendment_id = a.id
                     WHERE a.author_id = au.id), 0) AS total_brl
    FROM author au
    WHERE au.person_id IS NULL
      AND upper(immutable_unaccent(au.display_name)) LIKE upper(immutable_unaccent(:pattern)) ESCAPE '\\'
    ORDER BY total_brl DESC, au.display_name, au.id
    LIMIT :limit
""")

_SUPPLIERS = text("""
    SELECT supplier_id, cnpj, name, total_brl, payer_count
    FROM supplier_totals
    WHERE upper(immutable_unaccent(name)) LIKE upper(immutable_unaccent(:pattern)) ESCAPE '\\'
      AND kind IN ('company', 'public_entity', 'airline_no_cnpj')
    ORDER BY total_brl DESC, name, supplier_id
    LIMIT :limit
""")

_SUPPLIER_BY_CNPJ = text("SELECT supplier_id, cnpj, name, total_brl, payer_count FROM supplier_totals WHERE cnpj = :c")


def _person_item(r) -> SearchItem:
    where = " / ".join(p for p in (r.party, r.uf) if p)
    return SearchItem(
        type="person", entity_id=person_entity_id(r.person_id), id=str(r.person_id), name=r.display_name,
        subtitle=ROLE_LABELS[r.house] + (f" · {where}" if where else ""), total_brl=float(r.total_brl),
        camara_id=r.camara_id, photo_url=r.photo_url,
    )


def _author_item(r) -> SearchItem:
    label = AUTHOR_KIND_LABELS.get(r.kind, r.kind)
    return SearchItem(
        type="author", entity_id=author_entity_id(r.id), id=str(r.id), name=r.display_name,
        subtitle=label + (f" · {r.uf}" if r.uf else ""), total_brl=float(r.total_brl),
    )


def _supplier_item(r) -> SearchItem:
    return SearchItem(
        type="company" if r.cnpj else "supplier", entity_id=supplier_entity_id(r.supplier_id, r.cnpj),
        id=r.cnpj or str(r.supplier_id), name=r.name, subtitle=f"{r.payer_count} pagador(es)",
        total_brl=float(r.total_brl),
    )


async def search(session: AsyncSession, q: str, limit: int) -> SearchResponse:
    term = q.strip()
    if not term:
        return SearchResponse(query=q, items=[])
    if CNPJ_RE.match(term):
        row = (await session.execute(_SUPPLIER_BY_CNPJ, {"c": term})).first()
        return SearchResponse(query=q, items=[_supplier_item(row)] if row else [])
    params = {"pattern": like_pattern(term), "limit": limit}
    people = [_person_item(r) for r in (await session.execute(_PEOPLE, params)).all()]
    authors = [_author_item(r) for r in (await session.execute(_AUTHORS, params)).all()]
    suppliers = [_supplier_item(r) for r in (await session.execute(_SUPPLIERS, params)).all()]
    payers = sorted(people + authors, key=lambda i: (-i.total_brl, i.name, i.entity_id))
    chosen_payers, chosen_suppliers = allocate(payers, suppliers, limit)
    return SearchResponse(query=q, items=chosen_payers + chosen_suppliers)
