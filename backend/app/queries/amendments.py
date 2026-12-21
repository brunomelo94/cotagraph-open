"""Amendments context reads (ADR-019, ADR-021): amendment money of a person or of one author.

Rows are aggregated per (amendment, beneficiary supplier, payment year), signed (estornos net out),
with every type the data profile loaded. A person's amendments are those of all the person's
authors (a cross-house person has one author per house); attribution never moves to a successor
(`indicated_by_*` stays a payment attribute, ADR-021 §5). The year filter is the payment year,
like the legacy `amendments.year`. The by-year / by-type summaries are computed server-side over
the same filters, so charts never depend on a client-side page.

`get_amendment` reads one amendment by its code: attributes, author, payment totals, beneficiaries and
its convênios (ADR-023). A convênio's `value_brl` is the agreement value, never a payment: it is shown
beside the amendment but never added to its totals. External links come only from
`queries/external_links.py` (ADR-023 §5).
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries import external_links
from app.queries.entity_ids import author_entity_id, person_entity_id, supplier_entity_id
from app.queries.errors import NotFound

AmendmentType = Literal["finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator"]

# CGU "Tipo de Emenda" label of each type slug (glossary: amendment `type`), as the source spells it.
AMENDMENT_TYPE_LABELS: dict[str, str] = {
    "finalidade_definida": "Emenda Individual - Transferências com Finalidade Definida",
    "transferencia_especial": "Emenda Individual - Transferências Especiais",
    "bancada": "Emenda de Bancada",
    "comissao": "Emenda de Comissão",
    "relator": "Emenda de Relator",
}


class AmendmentItem(BaseModel):
    amendment_code: str
    amendment_year: int
    type: AmendmentType
    amendment_type: str               # CGU label of `type` (legacy field name)
    author_id: int
    author_kind: str
    house: str | None
    supplier_id: int
    beneficiary_entity_id: str
    beneficiary_name: str
    beneficiary_cnpj: str | None      # null for masked individuals / unidentified beneficiaries
    beneficiary_kind: str
    amount_brl: float                 # signed, líquido
    payment_count: int
    year: int                         # payment year
    convenio_count: int               # convênios of the whole amendment (same on each of its rows)


class YearTotal(BaseModel):
    year: int
    total_brl: float
    payment_count: int


class TypeTotal(BaseModel):
    type: AmendmentType
    amendment_type: str
    total_brl: float
    payment_count: int


class AmendmentPage(BaseModel):
    total: int
    total_brl: float
    items: list[AmendmentItem]
    by_year: list[YearTotal]
    by_type: list[TypeTotal]


def _filters(person_id: int | None, author_id: int | None, year: int | None, type_: str | None) -> tuple[str, dict]:
    if (person_id is None) == (author_id is None):
        raise ValueError("exactly one of person_id / author_id")
    where = ["au.person_id = :owner"] if person_id is not None else ["au.id = :owner"]
    params: dict = {"owner": person_id if person_id is not None else author_id}
    if year is not None:
        where.append("ap.payment_month >= make_date(:year, 1, 1) AND ap.payment_month < make_date(:year + 1, 1, 1)")
        params["year"] = year
    if type_ is not None:
        where.append("ap.type = :type")
        params["type"] = type_
    return " AND ".join(where), params


_FROM = """
    FROM author au
    JOIN amendment a ON a.author_id = au.id
    JOIN amendment_payment ap ON ap.amendment_id = a.id
"""


async def list_amendments(
    session: AsyncSession,
    *,
    person_id: int | None = None,
    author_id: int | None = None,
    year: int | None = None,
    type_: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AmendmentPage:
    where, params = _filters(person_id, author_id, year, type_)
    grouped = f"""
        SELECT a.id AS amendment_id, a.code, a.year AS amendment_year, ap.type, au.id AS author_id,
               au.kind AS author_kind, au.house, ap.beneficiary_supplier_id AS supplier_id,
               extract(year FROM ap.payment_month)::integer AS year,
               sum(ap.value_brl) AS amount_brl, count(*) AS payment_count
        {_FROM}
        WHERE {where}
        GROUP BY a.id, a.code, a.year, ap.type, au.id, au.kind, au.house, ap.beneficiary_supplier_id,
                 extract(year FROM ap.payment_month)
    """
    head = (await session.execute(text(
        f"SELECT count(*) AS n, coalesce(sum(amount_brl), 0) AS total_brl FROM ({grouped}) g"
    ), params)).one()
    rows = (await session.execute(text(f"""
        SELECT g.*, supplier_display_name(s.canonical_name) AS beneficiary_name, s.cnpj, s.kind,
               (SELECT count(*) FROM amendment_convenio c WHERE c.amendment_id = g.amendment_id)::integer
                   AS convenio_count
        FROM ({grouped}) g JOIN supplier s ON s.id = g.supplier_id
        ORDER BY g.amount_brl DESC, g.code, g.supplier_id, g.year
        LIMIT :limit OFFSET :offset
    """), {**params, "limit": limit, "offset": offset})).all()
    by_year = (await session.execute(text(f"""
        SELECT extract(year FROM ap.payment_month)::integer AS year, sum(ap.value_brl) AS total_brl,
               count(*) AS payment_count
        {_FROM} WHERE {where} GROUP BY 1 ORDER BY 1
    """), params)).all()
    by_type = (await session.execute(text(f"""
        SELECT ap.type, sum(ap.value_brl) AS total_brl, count(*) AS payment_count
        {_FROM} WHERE {where} GROUP BY 1 ORDER BY 1
    """), params)).all()
    return AmendmentPage(
        total=head.n,
        total_brl=float(head.total_brl),
        items=[
            AmendmentItem(
                amendment_code=r.code,
                amendment_year=r.amendment_year,
                type=r.type,
                amendment_type=AMENDMENT_TYPE_LABELS[r.type],
                author_id=r.author_id,
                author_kind=r.author_kind,
                house=r.house,
                supplier_id=r.supplier_id,
                beneficiary_entity_id=supplier_entity_id(r.supplier_id, r.cnpj),
                beneficiary_name=r.beneficiary_name,
                beneficiary_cnpj=r.cnpj,
                beneficiary_kind=r.kind,
                amount_brl=float(r.amount_brl),
                payment_count=r.payment_count,
                year=r.year,
                convenio_count=r.convenio_count,
            )
            for r in rows
        ],
        by_year=[YearTotal(year=r.year, total_brl=float(r.total_brl), payment_count=r.payment_count) for r in by_year],
        by_type=[
            TypeTotal(type=r.type, amendment_type=AMENDMENT_TYPE_LABELS[r.type], total_brl=float(r.total_brl),
                      payment_count=r.payment_count)
            for r in by_type
        ],
    )


class AmendmentAuthor(BaseModel):
    author_id: int
    entity_id: str
    kind: str
    name: str
    person_id: int | None             # null for collective and unresolved authors
    person_entity_id: str | None
    pending_identification: bool      # person_unresolved: never shown as a person (ADR-022 CC-5)


class AmendmentTotals(BaseModel):
    total_brl: float                  # signed, líquido: payments only, never convênio values
    payment_count: int
    first_month: date | None
    last_month: date | None
    by_year: list[YearTotal]


class BeneficiaryLinks(BaseModel):
    portal: str | None                # Portal da Transparência pessoa-jurídica page (CNPJ suppliers only)


class AmendmentBeneficiary(BaseModel):
    supplier_id: int
    entity_id: str
    name: str
    cnpj: str | None
    kind: str
    total_brl: float
    payment_count: int
    links: BeneficiaryLinks


class ConvenioLinks(BaseModel):
    portal: str | None                # Portal da Transparência convênio page
    transferegov: str | None          # TransfereGov convênio page


class ConvenioItem(BaseModel):
    convenio_number: str              # as published (text; some are not purely numeric)
    convenente_name: str              # as named in the CGU file (it has no CNPJ)
    convenente_entity_id: str | None  # only when the name matched one of this amendment's beneficiaries
    object_description: str | None
    published_date: date | None
    value_brl: float                  # valor pactuado (agreement value), NOT a payment
    type: AmendmentType               # the row's own type (can differ from the amendment's, ADR-023)
    links: ConvenioLinks


class AmendmentLinks(BaseModel):
    portal_amendment: str | None      # null for synthetic `SI-…` codes


class AmendmentDetail(BaseModel):
    code: str
    synthetic_code: bool
    year: int
    type: AmendmentType
    amendment_type: str
    number: str | None
    function: str | None
    subfunction: str | None
    locality: str | None
    author: AmendmentAuthor
    totals: AmendmentTotals
    beneficiaries: list[AmendmentBeneficiary]
    convenios: list[ConvenioItem]
    links: AmendmentLinks


async def get_amendment(session: AsyncSession, code: str) -> AmendmentDetail:
    head = (await session.execute(text("""
        SELECT a.id, a.code, a.synthetic_code, a.year, a.type, a.number, a.function, a.subfunction, a.locality,
               au.id AS author_id, au.kind AS author_kind, au.display_name AS author_name, au.person_id
        FROM amendment a JOIN author au ON au.id = a.author_id
        WHERE a.code = :code
    """), {"code": code})).first()
    if head is None:
        raise NotFound(f"No amendment found with code={code}")
    params = {"aid": head.id}
    totals = (await session.execute(text("""
        SELECT coalesce(sum(value_brl), 0) AS total_brl, count(*) AS payment_count,
               min(payment_month) AS first_month, max(payment_month) AS last_month
        FROM amendment_payment WHERE amendment_id = :aid
    """), params)).one()
    by_year = (await session.execute(text("""
        SELECT extract(year FROM payment_month)::integer AS year, sum(value_brl) AS total_brl, count(*) AS payment_count
        FROM amendment_payment WHERE amendment_id = :aid GROUP BY 1 ORDER BY 1
    """), params)).all()
    beneficiaries = (await session.execute(text("""
        SELECT s.id AS supplier_id, supplier_display_name(s.canonical_name) AS name, s.cnpj, s.kind,
               sum(ap.value_brl) AS total_brl, count(*) AS payment_count
        FROM amendment_payment ap JOIN supplier s ON s.id = ap.beneficiary_supplier_id
        WHERE ap.amendment_id = :aid
        GROUP BY s.id, s.canonical_name, s.cnpj, s.kind
        ORDER BY total_brl DESC, s.id
    """), params)).all()
    convenios = (await session.execute(text("""
        SELECT c.id, c.convenio_number, c.convenente_name, c.object_description, c.published_date, c.value_brl,
               c.type, s.id AS convenente_supplier_id, s.cnpj AS convenente_cnpj
        FROM amendment_convenio c LEFT JOIN supplier s ON s.id = c.convenente_supplier_id
        WHERE c.amendment_id = :aid
        ORDER BY c.published_date DESC NULLS LAST, c.convenio_number, c.id
    """), params)).all()
    return AmendmentDetail(
        code=head.code,
        synthetic_code=head.synthetic_code,
        year=head.year,
        type=head.type,
        amendment_type=AMENDMENT_TYPE_LABELS[head.type],
        number=head.number,
        function=head.function,
        subfunction=head.subfunction,
        locality=head.locality,
        author=AmendmentAuthor(
            author_id=head.author_id,
            entity_id=author_entity_id(head.author_id),
            kind=head.author_kind,
            name=head.author_name,
            person_id=head.person_id,
            person_entity_id=person_entity_id(head.person_id) if head.person_id is not None else None,
            pending_identification=head.author_kind == "person_unresolved",
        ),
        totals=AmendmentTotals(
            total_brl=float(totals.total_brl),
            payment_count=totals.payment_count,
            first_month=totals.first_month,
            last_month=totals.last_month,
            by_year=[YearTotal(year=r.year, total_brl=float(r.total_brl), payment_count=r.payment_count) for r in by_year],
        ),
        beneficiaries=[
            AmendmentBeneficiary(
                supplier_id=r.supplier_id,
                entity_id=supplier_entity_id(r.supplier_id, r.cnpj),
                name=r.name,
                cnpj=r.cnpj,
                kind=r.kind,
                total_brl=float(r.total_brl),
                payment_count=r.payment_count,
                links=BeneficiaryLinks(portal=external_links.portal_legal_entity_url(r.cnpj)),
            )
            for r in beneficiaries
        ],
        convenios=[
            ConvenioItem(
                convenio_number=r.convenio_number,
                convenente_name=r.convenente_name,
                convenente_entity_id=(
                    supplier_entity_id(r.convenente_supplier_id, r.convenente_cnpj)
                    if r.convenente_supplier_id is not None else None
                ),
                object_description=r.object_description,
                published_date=r.published_date,
                value_brl=float(r.value_brl),
                type=r.type,
                links=ConvenioLinks(
                    portal=external_links.portal_convenio_url(r.convenio_number),
                    transferegov=external_links.transferegov_convenio_url(r.convenio_number),
                ),
            )
            for r in convenios
        ],
        links=AmendmentLinks(portal_amendment=external_links.portal_amendment_url(head.code)),
    )
