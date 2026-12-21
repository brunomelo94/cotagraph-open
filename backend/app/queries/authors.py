"""Identity context reads for amendment authors (ADR-021, ADR-022 CC-5).

An author is one SIOP author code. Person authors (`deputy`, `senator`) point at a person, whose
page is the person page (`person_entity_id`). Collective authors (`bancada`, `comissao`,
`relator`, `unknown`) and unresolved person codes (`person_unresolved`) are not people: they get
a simple author page with code and totals; unresolved codes are flagged
`pending_identification` ("Autor pendente de identificação") and never shown as a person.
"""
from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import author_entity_id, person_entity_id
from app.queries.errors import NotFound

PERSON_KINDS = frozenset({"deputy", "senator"})


class AuthorStats(BaseModel):
    total_amendments_brl: float
    amendment_count: int
    amendment_payment_count: int


class AuthorDetail(BaseModel):
    author_id: int
    entity_id: str
    kind: str
    name: str
    siop_code: str | None
    uf: str | None
    house: str | None
    person_id: int | None
    person_entity_id: str | None
    pending_identification: bool
    stats: AuthorStats


async def get_author(session: AsyncSession, author_id: int) -> AuthorDetail:
    row = (await session.execute(text("""
        SELECT au.id, au.kind, au.display_name, au.siop_code, au.uf, au.house, au.person_id,
               coalesce(sum(ap.value_brl), 0) AS amendment_brl,
               count(DISTINCT ap.amendment_id) AS amendment_count,
               count(ap.id) AS amendment_payment_count
        FROM author au
        LEFT JOIN amendment a ON a.author_id = au.id
        LEFT JOIN amendment_payment ap ON ap.amendment_id = a.id
        WHERE au.id = :aid
        GROUP BY au.id
    """), {"aid": author_id})).first()
    if row is None:
        raise NotFound(f"No author found with author_id={author_id}")
    return AuthorDetail(
        author_id=row.id,
        entity_id=author_entity_id(row.id),
        kind=row.kind,
        name=row.display_name,
        siop_code=row.siop_code,
        uf=row.uf,
        house=row.house,
        person_id=row.person_id,
        person_entity_id=person_entity_id(row.person_id) if row.person_id is not None else None,
        pending_identification=row.kind == "person_unresolved",
        stats=AuthorStats(
            total_amendments_brl=float(row.amendment_brl),
            amendment_count=row.amendment_count,
            amendment_payment_count=row.amendment_payment_count,
        ),
    )


async def person_of_author(session: AsyncSession, author_id: int) -> int | None:
    """The person behind a person author, None for collective/unresolved authors; NotFound if unknown."""
    row = (await session.execute(text("SELECT person_id FROM author WHERE id = :aid"), {"aid": author_id})).first()
    if row is None:
        raise NotFound(f"No author found with author_id={author_id}")
    return row.person_id
