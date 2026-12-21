"""Suppliers context reads (ADR-019 §3, ADR-021 §6, ADR-022): supplier profile and payers.

The profile reads the `supplier_totals` read model (signed amendment + quota money, quota split by
house, unified payer count, graph eligibility). Payers are computed from the facts with exactly the
payer key `supplier_totals` counts, so `payers.total == profile.payer_count` once the read model
is refreshed: `person:<id>` (an author person or a quota mandate's person; one person across houses
and sources counts once), `author:<id>` (collective or unresolved author), `holder:<house>:<label>`
(quota rows without mandate, e.g. leadership).
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import author_entity_id, person_entity_id, supplier_entity_id
from app.queries.errors import NotFound
from app.queries.people import ROLE_BY_HOUSE, camara_id_sql, photo_url_sql

log = logging.getLogger(__name__)


class SupplierYear(BaseModel):
    year: int
    amendment_brl: float
    quota_brl: float
    quota_camara_brl: float
    quota_senado_brl: float
    ceap_brl: float  # compatibility alias of quota_brl (CC-3)


class RegistryCard(BaseModel):
    """The Receita Federal's registry card of a supplier (`supplier_registry`, ADR-028, ADR-030): enrichment read beside
    the supplier, never a reclassification. For a supplier whose CNPJ is a branch (`is_headquarters = false`),
    `opening_date` is the head office's while status, CNAE, UF and municipality are the branch's own."""
    legal_name: str                   # razão social; CPF runs of MEI names are masked at load
    legal_nature_code: str | None
    legal_nature: str | None
    share_capital_brl: float | None
    company_size: str | None          # porte
    is_headquarters: bool | None
    registration_status: str | None   # situação cadastral
    registration_status_date: date | None
    opening_date: date | None         # início de atividade
    cnae_main_code: str | None
    cnae_main: str | None
    cnae_secondary_codes: list[str]
    uf: str | None
    municipality: str | None
    snapshot: str                     # the release month ('YYYY-MM') the card comes from


class SupplierProfile(BaseModel):
    supplier_id: int
    entity_id: str
    cnpj: str | None
    name: str
    kind: str
    uf: str | None
    municipality: str | None
    graph_eligible: bool
    in_graph: bool | None             # null = the Neo4j lookup failed (unknown, not absent)
    amendment_brl: float
    quota_brl: float
    quota_camara_brl: float
    quota_senado_brl: float
    ceap_brl: float                   # compatibility alias of quota_brl
    total_brl: float
    payer_count: int
    amendment_payer_count: int
    quota_payer_count: int
    is_shared: bool
    amendment_types: list[str]
    by_year: list[SupplierYear]
    registry: RegistryCard | None     # null: no Receita registry row (not loaded, or not in the release)


PayerType = Literal["person", "author", "holder"]


class SupplierPayer(BaseModel):
    payer_type: PayerType
    entity_id: str | None             # person_{id} / author_{id}; null for a holder label
    person_id: int | None
    author_id: int | None
    camara_id: int | None
    photo_url: str | None = None      # a person payer's official photo (ADR-025)
    name: str
    role: str | None                  # deputy / senator (current mandate) for people
    author_kind: str | None           # for author payers
    house: str | None
    party: str | None
    uf: str | None
    state: str | None                 # compatibility alias of uf
    amendment_brl: float
    quota_brl: float
    quota_camara_brl: float
    quota_senado_brl: float
    ceap_brl: float                   # compatibility alias of quota_brl
    total_brl: float


class SupplierPayerPage(BaseModel):
    total: int
    items: list[SupplierPayer]


_IN_GRAPH_BY_ID = "MATCH (s:Supplier {supplier_id: $sid}) RETURN count(s) > 0 AS in_graph"


async def supplier_id_for_cnpj(session: AsyncSession, cnpj: str) -> int:
    sid = (await session.execute(text("SELECT supplier_id FROM supplier_totals WHERE cnpj = :c"), {"c": cnpj})).scalar()
    if sid is None:
        raise NotFound(f"Company {cnpj} not found")
    return sid


async def _in_graph(neo4j, supplier_id: int) -> bool | None:
    try:
        record = await (await neo4j.run(_IN_GRAPH_BY_ID, sid=supplier_id)).single()
        return bool(record["in_graph"]) if record else False
    except Exception:  # noqa: BLE001 — any Neo4j failure degrades this one field, never 500s
        log.warning("Neo4j in_graph lookup failed for supplier_id=%s; returning null", supplier_id, exc_info=True)
        return None


_REGISTRY = """
    SELECT legal_name, legal_nature_code, legal_nature, share_capital_brl, company_size, is_headquarters,
           registration_status, registration_status_date, opening_date, cnae_main_code, cnae_main,
           cnae_secondary_codes, uf, municipality, snapshot
    FROM supplier_registry WHERE supplier_id = :s
"""


async def _registry(session: AsyncSession, supplier_id: int) -> RegistryCard | None:
    r = (await session.execute(text(_REGISTRY), {"s": supplier_id})).first()
    if r is None:
        return None
    return RegistryCard(
        legal_name=r.legal_name,
        legal_nature_code=r.legal_nature_code,
        legal_nature=r.legal_nature,
        share_capital_brl=float(r.share_capital_brl) if r.share_capital_brl is not None else None,
        company_size=r.company_size,
        is_headquarters=r.is_headquarters,
        registration_status=r.registration_status,
        registration_status_date=r.registration_status_date,
        opening_date=r.opening_date,
        cnae_main_code=r.cnae_main_code,
        cnae_main=r.cnae_main,
        cnae_secondary_codes=list(r.cnae_secondary_codes or []),
        uf=r.uf,
        municipality=r.municipality,
        snapshot=r.snapshot,
    )


async def get_supplier(session: AsyncSession, neo4j, supplier_id: int) -> SupplierProfile:
    row = (await session.execute(text("SELECT * FROM supplier_totals WHERE supplier_id = :s"),
                                 {"s": supplier_id})).first()
    if row is None:
        raise NotFound(f"Supplier {supplier_id} not found")
    years = (await session.execute(text("""
        SELECT year, sum(amendment_brl) AS amendment_brl, sum(camara_brl) AS camara_brl, sum(senado_brl) AS senado_brl
        FROM (
            SELECT extract(year FROM payment_month)::integer AS year, value_brl AS amendment_brl,
                   0::numeric AS camara_brl, 0::numeric AS senado_brl
            FROM amendment_payment WHERE beneficiary_supplier_id = :s
            UNION ALL
            SELECT year, 0, CASE WHEN house = 'camara' THEN net_brl ELSE 0 END,
                   CASE WHEN house = 'senado' THEN net_brl ELSE 0 END
            FROM quota_expense WHERE supplier_id = :s
        ) u
        GROUP BY year ORDER BY year
    """), {"s": supplier_id})).all()
    quota = float(row.quota_brl)
    return SupplierProfile(
        supplier_id=row.supplier_id,
        entity_id=supplier_entity_id(row.supplier_id, row.cnpj),
        cnpj=row.cnpj,
        name=row.name,
        kind=row.kind,
        uf=row.uf,
        municipality=row.municipality,
        graph_eligible=row.graph_eligible,
        in_graph=await _in_graph(neo4j, row.supplier_id) if row.graph_eligible else False,
        amendment_brl=float(row.amendment_brl),
        quota_brl=quota,
        quota_camara_brl=float(row.quota_camara_brl),
        quota_senado_brl=float(row.quota_senado_brl),
        ceap_brl=quota,
        total_brl=float(row.total_brl),
        payer_count=row.payer_count,
        amendment_payer_count=row.amendment_payer_count,
        quota_payer_count=row.quota_payer_count,
        is_shared=row.is_shared,
        amendment_types=list(row.amendment_types),
        by_year=[
            SupplierYear(year=y.year, amendment_brl=float(y.amendment_brl),
                         quota_brl=float(y.camara_brl + y.senado_brl), quota_camara_brl=float(y.camara_brl),
                         quota_senado_brl=float(y.senado_brl), ceap_brl=float(y.camara_brl + y.senado_brl))
            for y in years
        ],
        registry=await _registry(session, supplier_id),
    )


_PAYERS = f"""
    WITH paid AS (
        SELECT coalesce('person:' || au.person_id, 'author:' || au.id) AS payer,
               au.person_id, CASE WHEN au.person_id IS NULL THEN au.id END AS author_id,
               NULL::text AS holder_house, NULL::text AS holder_label,
               sum(p.value_brl) AS amendment_brl, 0::numeric AS camara_brl, 0::numeric AS senado_brl
        FROM amendment_payment p
        JOIN amendment a ON a.id = p.amendment_id
        JOIN author au ON au.id = a.author_id
        WHERE p.beneficiary_supplier_id = :s
        GROUP BY 1, 2, 3
        UNION ALL
        SELECT coalesce('person:' || m.person_id, 'holder:' || q.house || ':' || q.holder_label),
               m.person_id, NULL::integer,
               CASE WHEN m.person_id IS NULL THEN q.house END,
               CASE WHEN m.person_id IS NULL THEN q.holder_label END,
               0::numeric,
               coalesce(sum(q.net_brl) FILTER (WHERE q.house = 'camara'), 0),
               coalesce(sum(q.net_brl) FILTER (WHERE q.house = 'senado'), 0)
        FROM quota_expense q
        LEFT JOIN mandate m ON m.id = q.mandate_id
        WHERE q.supplier_id = :s
        GROUP BY 1, 2, 3, 4, 5
    ), agg AS (
        SELECT payer, max(person_id) AS person_id, max(author_id) AS author_id,
               max(holder_house) AS holder_house, max(holder_label) AS holder_label,
               sum(amendment_brl) AS amendment_brl, sum(camara_brl) AS camara_brl, sum(senado_brl) AS senado_brl,
               sum(amendment_brl) + sum(camara_brl) + sum(senado_brl) AS total_brl
        FROM paid GROUP BY payer
    )
    SELECT agg.*, count(*) OVER () AS total,
           coalesce(c.display_name, au.display_name, agg.holder_label) AS name,
           c.party, coalesce(c.uf, au.uf) AS uf, coalesce(c.house, au.house, agg.holder_house) AS house,
           au.kind AS author_kind,
           CASE WHEN agg.person_id IS NOT NULL THEN {camara_id_sql('agg.person_id')} END AS camara_id,
           CASE WHEN agg.person_id IS NOT NULL THEN {photo_url_sql('agg.person_id', 'c.house')} END AS photo_url
    FROM agg
    LEFT JOIN person_current_mandate c ON c.person_id = agg.person_id
    LEFT JOIN author au ON au.id = agg.author_id
    ORDER BY agg.total_brl DESC, name, agg.payer
    LIMIT :limit OFFSET :offset
"""


def _payer(r) -> SupplierPayer:
    payer_type: PayerType = "person" if r.person_id is not None else "author" if r.author_id is not None else "holder"
    quota = r.camara_brl + r.senado_brl
    entity_id = (person_entity_id(r.person_id) if payer_type == "person"
                 else author_entity_id(r.author_id) if payer_type == "author" else None)
    return SupplierPayer(
        payer_type=payer_type,
        entity_id=entity_id,
        person_id=r.person_id,
        author_id=r.author_id,
        camara_id=r.camara_id,
        photo_url=r.photo_url,
        name=r.name,
        role=ROLE_BY_HOUSE.get(r.house) if payer_type == "person" else None,
        author_kind=r.author_kind,
        house=r.house,
        party=r.party,
        uf=r.uf,
        state=r.uf,
        amendment_brl=float(r.amendment_brl),
        quota_brl=float(quota),
        quota_camara_brl=float(r.camara_brl),
        quota_senado_brl=float(r.senado_brl),
        ceap_brl=float(quota),
        total_brl=float(r.total_brl),
    )


async def supplier_payers(session: AsyncSession, supplier_id: int, limit: int = 50, offset: int = 0) -> SupplierPayerPage:
    rows = (await session.execute(text(_PAYERS), {"s": supplier_id, "limit": limit, "offset": offset})).all()
    if not rows:
        total = 0
        if offset:
            total = (await session.execute(text(
                "SELECT count(*) FROM (" + _PAYERS.replace("LIMIT :limit OFFSET :offset", "") + ") x"
            ), {"s": supplier_id})).scalar_one()
        if not total:
            raise NotFound(f"Supplier {supplier_id} not found")
        return SupplierPayerPage(total=total, items=[])
    return SupplierPayerPage(total=rows[0].total, items=[_payer(r) for r in rows])
