"""Quota expenses context reads (ADR-019, ADR-022 CC-3): one "Cota parlamentar" per person.

CEAP (Câmara) and CEAPS (Senado) are one signed líquido total (`net_brl`, refunds included) with
a house breakdown. A person's quota covers every mandate of the person in either house; leadership
rows without a mandate (`holder_label`) belong to no person.
"""
from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import supplier_entity_id

TOP_SUPPLIERS = 20


class HouseTotal(BaseModel):
    house: str
    total_brl: float
    count: int


class CategoryTotal(BaseModel):
    category: str | None
    house: str
    total_brl: float
    count: int


class QuotaSupplier(BaseModel):
    supplier_id: int
    entity_id: str
    name: str
    cnpj: str | None
    kind: str
    total_brl: float
    count: int


class QuotaBreakdown(BaseModel):
    total_brl: float              # one Cota parlamentar total, líquido (CC-3)
    quota_camara_brl: float
    quota_senado_brl: float
    by_house: list[HouseTotal]
    by_category: list[CategoryTotal]
    top_suppliers: list[QuotaSupplier]


async def person_quota(session: AsyncSession, person_id: int, year: int | None = None) -> QuotaBreakdown:
    where = "m.person_id = :pid" + (" AND q.year = :year" if year is not None else "")
    params: dict = {"pid": person_id, **({"year": year} if year is not None else {})}
    base = f"FROM mandate m JOIN quota_expense q ON q.mandate_id = m.id WHERE {where}"
    by_house = (await session.execute(text(
        f"SELECT q.house, sum(q.net_brl) AS total_brl, count(*) AS n {base} GROUP BY q.house ORDER BY q.house"
    ), params)).all()
    by_category = (await session.execute(text(f"""
        SELECT q.category, q.house, sum(q.net_brl) AS total_brl, count(*) AS n {base}
        GROUP BY q.category, q.house ORDER BY sum(q.net_brl) DESC, q.house, q.category NULLS LAST
    """), params)).all()
    suppliers = (await session.execute(text(f"""
        SELECT t.supplier_id, supplier_display_name(s.canonical_name) AS name, s.cnpj, s.kind, t.total_brl, t.n
        FROM (SELECT q.supplier_id, sum(q.net_brl) AS total_brl, count(*) AS n {base} GROUP BY q.supplier_id) t
        JOIN supplier s ON s.id = t.supplier_id
        ORDER BY t.total_brl DESC, t.supplier_id
        LIMIT {TOP_SUPPLIERS}
    """), params)).all()
    houses = {r.house: r.total_brl for r in by_house}
    return QuotaBreakdown(
        total_brl=float(sum(houses.values(), start=0)),
        quota_camara_brl=float(houses.get("camara", 0)),
        quota_senado_brl=float(houses.get("senado", 0)),
        by_house=[HouseTotal(house=r.house, total_brl=float(r.total_brl), count=r.n) for r in by_house],
        by_category=[
            CategoryTotal(category=r.category, house=r.house, total_brl=float(r.total_brl), count=r.n)
            for r in by_category
        ],
        top_suppliers=[
            QuotaSupplier(supplier_id=r.supplier_id, entity_id=supplier_entity_id(r.supplier_id, r.cnpj),
                          name=r.name, cnpj=r.cnpj, kind=r.kind, total_brl=float(r.total_brl), count=r.n)
            for r in suppliers
        ],
    )
