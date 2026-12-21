"""Suppliers context: the Quadro de Sócios e Administradores (QSA) of a supplier (ADR-028 §5-7).

Reads `supplier_partner`, which stores the partners exactly as the Receita Federal publishes them: a natural
person's (or foreign partner's) document is the Receita's own mask `***123456**`, never a CPF, enforced by CHECK
constraints at load time. The API passes the stored value through unchanged (Q1 option A: shown as published,
with a note in the UI), never reconstructs or completes it, and never exposes the normalised name kept for the
later CC-4 matching rule or the row hash. Nothing here matches a partner to a person (Q2 option A).
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.errors import NotFound

PartnerKind = Literal["legal_entity", "natural_person", "foreign"]


class Partner(BaseModel):
    kind: PartnerKind
    name: str                         # as published (upper case); CPF runs of MEI names already masked at load
    document: str | None              # natural/foreign: the Receita's mask; legal entity: CNPJ root (8) or CNPJ (14)
    qualification: str | None         # e.g. "Sócio-Administrador"
    entry_date: date | None


class PartnerPage(BaseModel):
    total: int
    snapshot: str | None              # the release month ('YYYY-MM') of the rows; null when there are none
    items: list[Partner]


# Entry date ascending (NULL last), then name, then id: deterministic, oldest partners first.
_PARTNERS = """
    SELECT partner_kind, partner_name, partner_document, qualification, entry_date, snapshot,
           count(*) OVER () AS total
    FROM supplier_partner
    WHERE supplier_id = :s
    ORDER BY entry_date ASC NULLS LAST, partner_name, id
    LIMIT :limit OFFSET :offset
"""


async def list_partners(session: AsyncSession, supplier_id: int, limit: int = 50, offset: int = 0) -> PartnerPage:
    """The partners of a supplier, paged. A known supplier without partners (public bodies have no QSA, a
    supplier absent from the release, or a profile that skips the partner files) is an empty page, not a 404."""
    exists = (await session.execute(text("SELECT 1 FROM supplier WHERE id = :s"), {"s": supplier_id})).scalar()
    if exists is None:
        raise NotFound(f"Supplier {supplier_id} not found")
    rows = (await session.execute(text(_PARTNERS), {"s": supplier_id, "limit": limit, "offset": offset})).all()
    if rows:
        total, snapshot = rows[0].total, rows[0].snapshot
    elif offset:  # a page past the end still reports the real total
        total, snapshot = (await session.execute(text(
            "SELECT count(*), max(snapshot) FROM supplier_partner WHERE supplier_id = :s"), {"s": supplier_id}
        )).one()
    else:
        total, snapshot = 0, None
    return PartnerPage(
        total=total,
        snapshot=snapshot,
        items=[Partner(kind=r.partner_kind, name=r.partner_name, document=r.partner_document,
                       qualification=r.qualification, entry_date=r.entry_date) for r in rows],
    )
