"""Indicators context reads (ADR-024): the catalogue, the filtered rows of each indicator view and the
evidence behind one row.

The nine materialised views `indicator_<code>` (migrations 016, 019 and 022) hold the rows; this module only reads them.
`INDICATORS` is the one Python registry of the public catalogue: code, pt-BR title, grain, formula,
thresholds, the filters each indicator supports and the sources it draws on. It mirrors
`docs/data/indicators_methodology.md` (a backend test keeps the titles, the disclaimer and the money and
percentage thresholds equal to the doc). Changing a threshold is a migration plus an edit of the doc and
of this registry (ADR-024 §4).

Privacy and framing (ADR-024 §5, §7, §8): every supplier in a row is graph-eligible by construction; the
evidence of a row also lists payments that count in the row's total but may not be named (a masked individual
aggregate, an unidentified beneficiary, the payment intermediary, an unresolved author), and those are
written with a neutral label and no identifier. Nothing here ever names a person who is not a resolved
parliamentarian or a collective author: `dirigente_comum` (ADR-031) counts the QSA members its entities share
(`partner_count`) and never reads or returns their names or masked documents.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries.entity_ids import author_entity_id, person_entity_id, supplier_entity_id
from app.queries.errors import FilterNotApplicable, NotFound

LegalNatureGroup = Literal["for_profit", "nonprofit", "public", "unknown"]
AuthorKind = Literal["person", "bancada", "comissao", "relator"]
House = Literal["camara", "senado"]
PaymentPath = Literal["convenio", "direto", "misto"]

# The mandatory methodological disclaimer, verbatim from docs/data/indicators_methodology.md (one home there;
# a test compares the two). Rendered on every surface that shows an indicator: catalogue, list, every export.
DISCLAIMER_PT = (
    "Aviso legal e metodológico: os indicadores apresentados pelo Cotagraph são métricas estatísticas calculadas "
    "automaticamente a partir de bases públicas oficiais (Portal da Transparência/CGU, Câmara dos Deputados e "
    "Senado Federal). A presença de um parlamentar, órgão público ou empresa nestes indicadores reflete apenas "
    "padrões matemáticos de concentração, sobreposição ou recorrência de pagamentos públicos e não constitui "
    "acusação, indício ou prova de irregularidade, ilegalidade ou improbidade. Toda hipótese investigativa requer "
    "verificação documental primária e contraditório."
)

# Neutral labels for what an evidence row may not name.
UNRESOLVED_AUTHOR_LABEL = "Autor não identificado"
MASKED_INDIVIDUALS_LABEL = "Pessoas físicas (agregado)"
UNIDENTIFIED_LABEL = "Beneficiário não identificado"
INTERMEDIARY_LABEL = "Intermediário de pagamento"

# Human labels of the sources an indicator draws on (dataset_partition.source) for the export header.
SOURCE_LABELS = {
    "cgu_amendments": "Portal da Transparência/CGU, emendas parlamentares",
    "ceap": "Câmara dos Deputados, cota parlamentar (CEAP)",
    "ceaps": "Senado Federal, cota parlamentar (CEAPS)",
    "rfb_cnpj": "Receita Federal, Dados Abertos do CNPJ (cadastro de empresas)",
    "v2_read_model": "modelo de leitura do Cotagraph, onde os indicadores são recalculados a cada carga",
}


class Threshold(BaseModel):
    label: str
    value: float
    unit: Literal["brl", "pct", "count"]


@dataclass(frozen=True)
class IndicatorDef:
    code: str
    title: str                              # public pt-BR title (docs/data/indicators_methodology.md)
    grain: str
    formula: str                            # one neutral sentence; the thresholds are repeated in `thresholds`
    ranked_by: str
    thresholds: tuple[Threshold, ...]
    measure: str                            # the view column `rank` orders by and `min_brl` filters
    year_column: bool                       # one payment year per row (`year`), else the span `years`
    payer: Literal["person", "collective", "both"] | None   # which payer columns the view has
    sources: tuple[str, ...]
    # SQL predicates per filter (None = the indicator has no such attribute). Values are bound parameters.
    uf_sql: str
    house_sql: str | None = None
    party_sql: str | None = None
    author_kind_sql: str | None = None
    evidence: tuple[Literal["amendment", "quota"], ...] = ("amendment",)
    # `dirigente_comum` groups several entities: the legal-nature filter matches any entity of the set
    legal_nature_sql: str = "i.legal_nature_group = :legal_nature_group"

    @property
    def view(self) -> str:
        return f"indicator_{self.code}"

    @property
    def filters(self) -> list[str]:
        out = ["legal_nature_group"]
        if self.author_kind_sql:
            out.append("author_kind")
        if self.house_sql:
            out.append("house")
        out += ["uf"]
        if self.party_sql:
            out.append("party")
        return out + ["year", "min_brl"]


def _t(label: str, value: float, unit: str) -> Threshold:
    return Threshold(label=label, value=value, unit=unit)  # type: ignore[arg-type]


_PERSON = "i.house = :house"
_PARTY = "upper(i.party) = upper(:party)"
_AUTHOR_UF = "i.author_uf = :uf"
_AMENDMENT_SOURCES = ("cgu_amendments", "v2_read_model")

INDICATORS: dict[str, IndicatorDef] = {d.code: d for d in (
    IndicatorDef(
        code="sobreposicao",
        title="Fornecedor pago por emendas e pela cota parlamentar",
        grain="fornecedor (todos os anos carregados)",
        formula="Empresa que recebeu, no período carregado, pagamentos de emendas e da cota parlamentar acima dos "
                "valores mínimos, com poucos pagadores distintos na cota.",
        ranked_by="valor total (emendas + cota)",
        thresholds=(_t("Valor recebido de emendas (mínimo)", 5000, "brl"),
                    _t("Valor recebido da cota parlamentar (mínimo)", 5000, "brl"),
                    _t("Pagadores distintos da cota (máximo)", 5, "count")),
        measure="total_brl", year_column=False, payer=None,
        sources=("cgu_amendments", "ceap", "ceaps", "v2_read_model"),
        uf_sql="i.supplier_uf = :uf",
        evidence=("amendment", "quota"),
    ),
    IndicatorDef(
        code="autor_unico",
        title="Fornecedor com pagamentos concentrados em único autor",
        grain="fornecedor × ano de pagamento",
        formula="Empresa com fins lucrativos cujo valor recebido de emendas no ano atinge o mínimo e em que um único "
                "parlamentar responde por ao menos 80 % do total.",
        ranked_by="valor do principal autor",
        thresholds=(_t("Valor recebido de emendas no ano (mínimo)", 500000, "brl"),
                    _t("Parcela do principal autor (mínimo)", 80, "pct")),
        measure="top_brl", year_column=True, payer="person", sources=_AMENDMENT_SOURCES,
        uf_sql=_AUTHOR_UF, house_sql=_PERSON, party_sql=_PARTY, author_kind_sql="'person' = :author_kind",
    ),
    IndicatorDef(
        code="concentracao_autor",
        title="Parlamentar com orçamento concentrado em um beneficiário",
        grain="parlamentar × ano de pagamento",
        formula="Parlamentar cujo valor de emendas pagas no ano atinge o mínimo e em que um único beneficiário "
                "identificado recebeu ao menos 50 %.",
        ranked_by="valor do principal beneficiário",
        thresholds=(_t("Valor de emendas do parlamentar no ano (mínimo)", 5000000, "brl"),
                    _t("Parcela do principal beneficiário (mínimo)", 50, "pct")),
        measure="top_brl", year_column=True, payer="person", sources=_AMENDMENT_SOURCES,
        uf_sql=_AUTHOR_UF, house_sql=_PERSON, party_sql=_PARTY, author_kind_sql="'person' = :author_kind",
    ),
    IndicatorDef(
        code="concentracao_coletiva",
        title="Ente público financiado majoritariamente por um autor coletivo",
        grain="fornecedor × ano de pagamento",
        formula="Ente público cujo valor recebido de emendas no ano atinge o mínimo e em que uma única bancada, "
                "comissão ou relatoria responde por ao menos 80 % do total.",
        ranked_by="valor do principal autor coletivo",
        thresholds=(_t("Valor recebido de emendas no ano (mínimo)", 5000000, "brl"),
                    _t("Parcela do principal autor coletivo (mínimo)", 80, "pct")),
        measure="top_brl", year_column=True, payer="collective", sources=_AMENDMENT_SOURCES,
        uf_sql=_AUTHOR_UF, author_kind_sql="i.author_kind = :author_kind",
    ),
    IndicatorDef(
        code="cota_compartilhada",
        title="Fornecedor da cota compartilhado por parlamentares da mesma UF nas duas Casas",
        grain="fornecedor × ano",
        formula="Empresa paga pela cota parlamentar no ano, acima do valor mínimo, por dois ou três parlamentares da "
                "mesma UF, com a Câmara e o Senado representados.",
        ranked_by="valor total da cota",
        thresholds=(_t("Parlamentares pagadores no ano (mínimo)", 2, "count"),
                    _t("Parlamentares pagadores no ano (máximo)", 3, "count"),
                    _t("Casas representadas", 2, "count"),
                    _t("Valor da cota no ano (mínimo)", 100000, "brl")),
        measure="total_brl", year_column=True, payer=None, sources=("ceap", "ceaps", "v2_read_model"),
        uf_sql=_AUTHOR_UF, house_sql=":house = ANY(i.houses)", evidence=("quota",),
    ),
    IndicatorDef(
        code="fora_da_uf",
        title="Empresa beneficiária fora da UF do mandato do autor",
        grain="parlamentar × fornecedor × ano de pagamento",
        formula="Empresa com fins lucrativos sediada em UF diferente da do mandato do autor da emenda, que recebeu "
                "do mesmo parlamentar, no ano, ao menos o valor mínimo.",
        ranked_by="valor pago fora da UF",
        thresholds=(_t("Valor recebido fora da UF do mandato no ano (mínimo)", 100000, "brl"),),
        measure="total_brl", year_column=True, payer="person", sources=_AMENDMENT_SOURCES,
        uf_sql=_AUTHOR_UF, house_sql=_PERSON, party_sql=_PARTY, author_kind_sql="'person' = :author_kind",
    ),
    IndicatorDef(
        code="recorrencia",
        title="Par autor–beneficiário recorrente em vários anos",
        grain="autor × fornecedor (todos os anos carregados)",
        formula="Mesmo autor (parlamentar, bancada, comissão ou relatoria) que pagou o mesmo beneficiário em ao menos "
                "três anos distintos, com valor total acima do mínimo.",
        ranked_by="valor total",
        thresholds=(_t("Anos distintos com pagamento (mínimo)", 3, "count"),
                    _t("Valor total pago no período (mínimo)", 500000, "brl")),
        measure="total_brl", year_column=False, payer="both", sources=_AMENDMENT_SOURCES,
        uf_sql=_AUTHOR_UF, house_sql=_PERSON, party_sql=_PARTY, author_kind_sql="i.author_kind = :author_kind",
    ),
    IndicatorDef(
        code="inicio_recente",
        title="Fornecedor com início de atividade recente",
        grain="fornecedor (todos os anos carregados)",
        formula="Empresa com fins lucrativos cujo primeiro pagamento de emenda ou de cota parlamentar ocorreu até 365 "
                "dias após a data de início de atividade no cadastro da Receita Federal e que recebeu, nesse prazo, "
                "ao menos o valor mínimo.",
        ranked_by="valor recebido nos primeiros 12 meses",
        thresholds=(_t("Prazo do primeiro pagamento após o início de atividade (dias, máximo)", 365, "count"),
                    _t("Valor recebido até 365 dias após o início de atividade (mínimo)", 80000, "brl")),
        measure="total_brl", year_column=False, payer=None,
        sources=("cgu_amendments", "ceap", "ceaps", "rfb_cnpj", "v2_read_model"),
        uf_sql="i.supplier_uf = :uf",
        evidence=("amendment", "quota"),
    ),
    IndicatorDef(
        code="dirigente_comum",
        title="Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar",
        grain="parlamentar × conjunto de entidades (todos os anos carregados)",
        formula="Pessoa física do quadro de sócios e administradores (QSA) da Receita Federal, reconhecida pelo nome "
                "e pelo CPF parcialmente mascarado que a Receita publica, presente em ao menos duas entidades (raízes "
                "de CNPJ distintas) pagas pelo mesmo parlamentar e que já constava do QSA no mês do primeiro "
                "pagamento a cada uma; ficam fora os conjuntos do mesmo grupo empresarial e as redes federadas ou "
                "filantrópicas. É um vínculo cadastral em base pública, não identidade confirmada.",
        ranked_by="valor pago pelo parlamentar às entidades",
        thresholds=(_t("Raízes de CNPJ distintas com a mesma pessoa no QSA (mínimo)", 2, "count"),
                    _t("Pessoas do QSA em comum desde o primeiro pagamento (mínimo)", 1, "count")),
        measure="total_brl", year_column=False, payer="person",
        sources=("cgu_amendments", "rfb_cnpj", "v2_read_model"),
        uf_sql=_AUTHOR_UF, house_sql=_PERSON, party_sql=_PARTY, author_kind_sql="'person' = :author_kind",
        legal_nature_sql=":legal_nature_group = ANY(i.legal_nature_groups)",
    ),
)}


@dataclass(frozen=True)
class IndicatorFilters:
    legal_nature_group: str | None = None
    author_kind: str | None = None
    house: str | None = None
    uf: str | None = None
    party: str | None = None
    year: int | None = None
    min_brl: Decimal | None = None

    def active(self) -> list[tuple[str, str]]:
        """The filters in use as (name, text) pairs, in a fixed order (export header and filenames)."""
        out: list[tuple[str, str]] = []
        for name in ("legal_nature_group", "author_kind", "house", "uf", "party", "year", "min_brl"):
            value = getattr(self, name)
            if value is not None:
                out.append((name, format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)))
        return out


def get_definition(code: str) -> IndicatorDef:
    try:
        return INDICATORS[code]
    except KeyError:
        raise NotFound(f"No indicator found with code={code}") from None


# --- response models -----------------------------------------------------------------------------------

class IndicatorSummary(BaseModel):
    code: str
    title: str
    grain: str
    formula: str
    ranked_by: str
    thresholds: list[Threshold]
    filters: list[str]
    has_year: bool                      # rows carry one payment `year` (else the span `years`)
    row_count: int                      # rows of the view today, unfiltered
    sources: list[str]                  # dataset_partition sources the indicator draws on
    disclaimer: str


class IndicatorCatalogue(BaseModel):
    disclaimer: str
    indicators: list[IndicatorSummary]


class SupplierRef(BaseModel):
    entity_id: str
    name: str
    cnpj: str | None
    kind: str


class GroupEntity(BaseModel):
    """`dirigente_comum` only: one entity of the set, in the order of the parliamentarian's money."""
    supplier: SupplierRef
    legal_nature_group: LegalNatureGroup
    supplier_uf: str | None
    paid_brl: float                     # signed money the parliamentarian paid the entity (all loaded years)
    share_pct: float | None             # that money over all the amendment money the entity received
    payment_path: Literal["convenio", "direto"]


class PayerRef(BaseModel):
    entity_id: str
    name: str
    kind: str                           # person | bancada | comissao | relator


class IndicatorRow(BaseModel):
    row_key: str
    rank: int                           # by the indicator's money measure, within the year where there is one
    year: int | None                    # payment year; null for the indicators spanning all loaded years
    years: list[int] | None             # payment years of the loaded span (`sobreposicao`, `recorrencia`)
    legal_nature_group: LegalNatureGroup
    supplier: SupplierRef               # the supplier of the row (`concentracao_autor`: the top beneficiary)
    payer: PayerRef | None              # the author side (the top author where the rule has one); null if none
    payers: list[PayerRef]              # `cota_compartilhada` only: the two or three parliamentarians
    supplier_uf: str | None
    author_uf: str | None
    party: str | None
    house: House | None
    houses: list[House] | None          # `cota_compartilhada` only
    measure_brl: float                  # the value `rank` orders by and `min_brl` filters
    total_brl: float
    top_brl: float | None
    share_pct: float | None
    payer_count: int | None
    beneficiary_count: int | None
    year_count: int | None
    amendment_brl: float | None
    quota_brl: float | None
    opening_date: date | None = None    # `inicio_recente` only: the registry's start of activity
    first_payment_month: date | None = None   # `inicio_recente`, `dirigente_comum`: first day of the first payment month
    days_to_first_payment: int | None = None  # `inicio_recente` only: that day minus the opening date, never negative
    entities: list[GroupEntity] = []          # `dirigente_comum` only: every entity of the set (the first is `supplier`)
    entity_count: int | None = None           # `dirigente_comum` only
    partner_count: int | None = None          # `dirigente_comum` only: shared QSA members that pass the timeline gate
    payment_path: PaymentPath | None = None   # `dirigente_comum` only


class IndicatorPage(BaseModel):
    code: str
    title: str
    disclaimer: str
    total: int
    items: list[IndicatorRow]


# --- the catalogue -------------------------------------------------------------------------------------

async def get_catalogue(session: AsyncSession) -> IndicatorCatalogue:
    counts = (await session.execute(text(" UNION ALL ".join(
        f"SELECT '{d.code}' AS code, count(*) AS n FROM {d.view}" for d in INDICATORS.values())))).all()
    by_code = {r.code: r.n for r in counts}
    return IndicatorCatalogue(
        disclaimer=DISCLAIMER_PT,
        indicators=[
            IndicatorSummary(
                code=d.code, title=d.title, grain=d.grain, formula=d.formula, ranked_by=d.ranked_by,
                thresholds=list(d.thresholds), filters=d.filters, has_year=d.year_column,
                row_count=by_code[d.code], sources=list(d.sources), disclaimer=DISCLAIMER_PT,
            )
            for d in INDICATORS.values()
        ],
    )


# --- rows ----------------------------------------------------------------------------------------------

def _where(d: IndicatorDef, f: IndicatorFilters) -> tuple[str, dict]:
    """The WHERE clause of a list over `indicator_<code> i`; a filter the indicator does not have is an error
    (never a silently empty list)."""
    clauses: list[str] = []
    params: dict = {}

    def add(name: str, sql: str | None, value) -> None:
        if value is None:
            return
        if sql is None:
            raise FilterNotApplicable(f"The filter '{name}' does not apply to indicator '{d.code}'")
        clauses.append(sql)
        params[name] = value

    add("legal_nature_group", d.legal_nature_sql, f.legal_nature_group)
    add("author_kind", d.author_kind_sql, f.author_kind)
    add("house", d.house_sql, f.house)
    add("uf", d.uf_sql, f.uf.upper() if f.uf else None)
    add("party", d.party_sql, f.party)
    add("year", "i.year = :year" if d.year_column else ":year = ANY(i.years)", f.year)
    add("min_brl", f"i.{d.measure} >= :min_brl", f.min_brl)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def _select(d: IndicatorDef) -> str:
    payer_select, payer_join = "", ""
    if d.payer in ("person", "both"):
        payer_select += ", pe.display_name AS payer_person_name"
        payer_join += " LEFT JOIN person pe ON pe.id = i.person_id"
    if d.payer in ("collective", "both"):
        payer_select += ", au.display_name AS payer_author_name"
        payer_join += " LEFT JOIN author au ON au.id = i.author_id"
    return (f"SELECT i.*, supplier_display_name(s.canonical_name) AS supplier_name, s.cnpj AS supplier_cnpj, "
            f"s.kind AS supplier_kind{payer_select} FROM {d.view} i JOIN supplier s ON s.id = i.supplier_id"
            f"{payer_join}")


def _order(d: IndicatorDef) -> str:
    return " ORDER BY i.year DESC, i.rank, i.row_key" if d.year_column else " ORDER BY i.rank, i.row_key"


def _f(value) -> float | None:
    return None if value is None else float(value)


def _entities(m, refs: dict[int, tuple[SupplierRef, str | None]]) -> list[GroupEntity]:
    ids = m.get("entity_supplier_ids")
    if not ids:
        return []
    return [
        GroupEntity(supplier=refs[sid][0], supplier_uf=refs[sid][1], legal_nature_group=nature,
                    paid_brl=float(paid), share_pct=_f(share), payment_path=path)
        for sid, paid, share, path, nature in zip(
            ids, m["entity_paid_brl"], m["entity_share_pct"], m["entity_payment_paths"],
            m["entity_legal_nature_groups"])
    ]


def _row(d: IndicatorDef, m, cluster: dict[int, PayerRef],
         refs: dict[int, tuple[SupplierRef, str | None]] | None = None) -> IndicatorRow:
    payer = None
    if m.get("person_id") is not None:
        payer = PayerRef(entity_id=person_entity_id(m["person_id"]), name=m["payer_person_name"], kind="person")
    elif m.get("author_id") is not None:
        payer = PayerRef(entity_id=author_entity_id(m["author_id"]), name=m["payer_author_name"], kind=m["author_kind"])
    years = m.get("years")
    return IndicatorRow(
        row_key=m["row_key"], rank=m["rank"], year=m.get("year"), years=list(years) if years is not None else None,
        legal_nature_group=m["legal_nature_group"],
        supplier=SupplierRef(entity_id=supplier_entity_id(m["supplier_id"], m["supplier_cnpj"]),
                             name=m["supplier_name"], cnpj=m["supplier_cnpj"], kind=m["supplier_kind"]),
        payer=payer,
        payers=[cluster[p] for p in (m.get("person_ids") or []) if p in cluster],
        supplier_uf=m.get("supplier_uf"), author_uf=m.get("author_uf"), party=m.get("party"),
        house=m.get("house"), houses=list(m["houses"]) if m.get("houses") is not None else None,
        measure_brl=float(m[d.measure]), total_brl=float(m["total_brl"]), top_brl=_f(m.get("top_brl")),
        share_pct=_f(m.get("share_pct")), payer_count=m.get("payer_count"),
        beneficiary_count=m.get("beneficiary_count"), year_count=m.get("year_count"),
        amendment_brl=_f(m.get("amendment_brl")), quota_brl=_f(m.get("quota_brl")),
        opening_date=m.get("opening_date"), first_payment_month=m.get("first_payment_month"),
        days_to_first_payment=m.get("days_to_first_payment"),
        entities=_entities(m, refs or {}), entity_count=m.get("entity_count"),
        partner_count=m.get("partner_count"), payment_path=m.get("payment_path"),
    )


async def _cluster_names(session: AsyncSession, raw_rows) -> dict[int, PayerRef]:
    ids = sorted({p for r in raw_rows for p in (r._mapping.get("person_ids") or [])})
    if not ids:
        return {}
    rows = (await session.execute(text("SELECT id, display_name FROM person WHERE id = ANY(:ids)"), {"ids": ids})).all()
    return {r.id: PayerRef(entity_id=person_entity_id(r.id), name=r.display_name, kind="person") for r in rows}


async def _entity_refs(session: AsyncSession, raw_rows) -> dict[int, tuple[SupplierRef, str | None]]:
    """The supplier references (and UF: the CGU one, else the registry's) of every entity of `dirigente_comum` rows."""
    ids = sorted({s for r in raw_rows for s in (r._mapping.get("entity_supplier_ids") or [])})
    if not ids:
        return {}
    rows = (await session.execute(text(
        "SELECT s.id, supplier_display_name(s.canonical_name) AS name, s.cnpj, s.kind, coalesce(s.uf, r.uf) AS uf "
        "FROM supplier s LEFT JOIN supplier_registry r ON r.supplier_id = s.id WHERE s.id = ANY(:ids)"
    ), {"ids": ids})).all()
    return {r.id: (SupplierRef(entity_id=supplier_entity_id(r.id, r.cnpj), name=r.name, cnpj=r.cnpj, kind=r.kind),
                   r.uf) for r in rows}


async def _fetch(session: AsyncSession, d: IndicatorDef, f: IndicatorFilters, *, limit: int | None = None,
                 offset: int = 0) -> tuple[int, list[IndicatorRow]]:
    where, params = _where(d, f)
    total = (await session.execute(text(f"SELECT count(*) FROM {d.view} i{where}"), params)).scalar_one()
    paging = " LIMIT :limit OFFSET :offset" if limit is not None else ""
    if limit is not None:
        params = {**params, "limit": limit, "offset": offset}
    raw = (await session.execute(text(_select(d) + where + _order(d) + paging), params)).all()
    cluster = await _cluster_names(session, raw)
    refs = await _entity_refs(session, raw)
    return total, [_row(d, r._mapping, cluster, refs) for r in raw]


async def list_rows(session: AsyncSession, code: str, filters: IndicatorFilters, *, limit: int = 50,
                    offset: int = 0) -> IndicatorPage:
    d = get_definition(code)
    total, items = await _fetch(session, d, filters, limit=limit, offset=offset)
    return IndicatorPage(code=d.code, title=d.title, disclaimer=DISCLAIMER_PT, total=total, items=items)


# --- provenance ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SourceLoad:
    source: str
    label: str
    partitions: tuple[tuple[str, datetime], ...]   # (partition key, loaded_at) of every live (ok) load


async def source_loads(session: AsyncSession, sources: tuple[str, ...]) -> list[SourceLoad]:
    """The live partitions of each source, newest ok load per (source, partition), from dataset_partition."""
    rows = (await session.execute(text("""
        SELECT DISTINCT ON (source, partition_key) source, partition_key, loaded_at
        FROM dataset_partition WHERE status = 'ok' AND source = ANY(:sources)
        ORDER BY source, partition_key, loaded_at DESC, id DESC
    """), {"sources": list(sources)})).all()
    out: list[SourceLoad] = []
    for source in sources:
        parts = tuple((r.partition_key, r.loaded_at) for r in rows if r.source == source)
        out.append(SourceLoad(source=source, label=SOURCE_LABELS[source], partitions=parts))
    return out


@dataclass(frozen=True)
class ListExport:
    definition: IndicatorDef
    filters: IndicatorFilters
    rows: list[IndicatorRow]
    sources: list[SourceLoad]


async def export_rows(session: AsyncSession, code: str, filters: IndicatorFilters) -> ListExport:
    """Every row of the list under the filters (no paging), with the provenance of its sources."""
    d = get_definition(code)
    _, rows = await _fetch(session, d, filters)
    return ListExport(d, filters, rows, await source_loads(session, d.sources))


# --- evidence ------------------------------------------------------------------------------------------

# Labels and identifiers of a payment that counts in a row's total but may not be named.
_AUTHOR_NAMEABLE = "au.kind NOT IN ('person_unresolved', 'unknown')"
_SUPPLIER_NAMEABLE = "supplier_graph_eligible(s.kind, s.cnpj)"
_BENEFICIARY_NAME = f"""CASE WHEN {_SUPPLIER_NAMEABLE} THEN supplier_display_name(s.canonical_name)
                             WHEN s.kind = 'individual_aggregate' THEN '{MASKED_INDIVIDUALS_LABEL}'
                             WHEN s.kind = 'unidentified' THEN '{UNIDENTIFIED_LABEL}'
                             ELSE '{INTERMEDIARY_LABEL}' END"""

_AMENDMENT_EVIDENCE = f"""
    SELECT 'amendment' AS evidence_kind, a.code AS amendment_code, a.year AS amendment_year, ap.type,
           CASE WHEN {_AUTHOR_NAMEABLE} THEN au.display_name ELSE '{UNRESOLVED_AUTHOR_LABEL}' END AS author_name,
           ap.payment_month,
           CASE WHEN {_SUPPLIER_NAMEABLE} THEN s.cnpj END AS beneficiary_cnpj,
           {_BENEFICIARY_NAME} AS beneficiary_name,
           (SELECT string_agg(DISTINCT c.convenio_number, '|' ORDER BY c.convenio_number)
            FROM amendment_convenio c WHERE c.amendment_id = a.id) AS convenio_numbers,
           ap.value_brl, ap.source_file, ap.source_row_hash
    FROM amendment_payment ap
    JOIN amendment a ON a.id = ap.amendment_id
    JOIN author au ON au.id = a.author_id
    JOIN supplier s ON s.id = ap.beneficiary_supplier_id
    {{extra_join}}
    WHERE {{where}}
    ORDER BY ap.payment_month, a.code, ap.value_brl DESC, ap.source_row_hash
"""

_QUOTA_EVIDENCE = f"""
    SELECT 'quota' AS evidence_kind, q.house, coalesce(pe.display_name, q.holder_label) AS person_name, q.year,
           q.month, q.expense_date, q.category, q.document_number,
           CASE WHEN {_SUPPLIER_NAMEABLE} THEN s.cnpj END AS beneficiary_cnpj,
           {_BENEFICIARY_NAME} AS beneficiary_name,
           q.net_brl, q.source_file, q.source_row_hash
    FROM quota_expense q
    JOIN supplier s ON s.id = q.supplier_id
    LEFT JOIN mandate m ON m.id = q.mandate_id
    LEFT JOIN person pe ON pe.id = m.person_id
    WHERE {{where}}
    ORDER BY q.year, q.month, q.house, q.source_row_hash
"""

_PAY_YEAR = "ap.payment_month >= make_date(:year, 1, 1) AND ap.payment_month < make_date(:year + 1, 1, 1)"


def _evidence_queries(d: IndicatorDef, m) -> list[tuple[str, dict]]:
    """The statements (amendment then quota) whose rows are the money behind one view row: the same
    payments the view summed, so the evidence adds up to the row's `total_brl`."""
    sid, year = m["supplier_id"], m.get("year")
    amendment = _AMENDMENT_EVIDENCE
    out: list[tuple[str, dict]] = []
    if d.code == "sobreposicao":
        out.append((amendment.format(extra_join="", where="ap.beneficiary_supplier_id = :sid"), {"sid": sid}))
        out.append((_QUOTA_EVIDENCE.format(where="q.supplier_id = :sid"), {"sid": sid}))
    elif d.code in ("autor_unico", "concentracao_coletiva"):
        out.append((amendment.format(extra_join="", where=f"ap.beneficiary_supplier_id = :sid AND {_PAY_YEAR}"),
                    {"sid": sid, "year": year}))
    elif d.code == "concentracao_autor":
        out.append((amendment.format(
            extra_join="", where=f"au.person_id = :pid AND {_PAY_YEAR}"), {"pid": m["person_id"], "year": year}))
    elif d.code == "cota_compartilhada":
        out.append((_QUOTA_EVIDENCE.format(
            where="q.supplier_id = :sid AND q.year = :year AND m.person_id = ANY(:pids)"),
            {"sid": sid, "year": year, "pids": list(m["person_ids"])}))
    elif d.code == "fora_da_uf":
        out.append((amendment.format(
            extra_join="JOIN indicator_amendment_author_uf() u ON u.amendment_id = a.id",
            where=f"u.person_id = :pid AND ap.beneficiary_supplier_id = :sid AND {_PAY_YEAR} "
                  "AND u.uf IS NOT NULL AND s.uf IS NOT NULL AND u.uf <> s.uf"),
            {"pid": m["person_id"], "sid": sid, "year": year}))
    elif d.code == "inicio_recente":
        # the payments the view summed: months beginning from the opening month to 365 days after the opening date
        opening = m["opening_date"]
        window = {"sid": sid, "wstart": opening.replace(day=1), "wend": opening + timedelta(days=365)}
        out.append((amendment.format(
            extra_join="", where="ap.beneficiary_supplier_id = :sid AND ap.payment_month BETWEEN :wstart AND :wend"),
            window))
        out.append((_QUOTA_EVIDENCE.format(
            where="q.supplier_id = :sid AND make_date(q.year, q.month, 1) BETWEEN :wstart AND :wend"), window))
    elif d.code == "dirigente_comum":
        # every payment of the parliamentarian's authors to the entities of the set, in every loaded year
        out.append((amendment.format(
            extra_join="", where="au.person_id = :pid AND ap.beneficiary_supplier_id = ANY(:sids)"),
            {"pid": m["person_id"], "sids": list(m["entity_supplier_ids"])}))
    elif d.code == "recorrencia":
        who = ("au.person_id = :payer", m["person_id"]) if m.get("person_id") is not None \
            else ("au.id = :payer", m["author_id"])
        out.append((amendment.format(extra_join="", where=f"{who[0]} AND ap.beneficiary_supplier_id = :sid"),
                    {"payer": who[1], "sid": sid}))
    return out


@dataclass(frozen=True)
class EvidenceExport:
    definition: IndicatorDef
    row: IndicatorRow
    evidence: list[dict]                # one dict per payment / expense, keys as read by `indicator_csv` (`evidence_columns`)
    sources: list[SourceLoad]


async def get_evidence(session: AsyncSession, code: str, row_key: str) -> EvidenceExport:
    d = get_definition(code)
    raw = (await session.execute(text(_select(d) + " WHERE i.row_key = :rk"), {"rk": row_key})).all()
    if not raw:
        raise NotFound(f"No row {row_key} in indicator {code}")
    m = raw[0]._mapping
    row = _row(d, m, await _cluster_names(session, raw), await _entity_refs(session, raw))
    evidence: list[dict] = []
    for sql, params in _evidence_queries(d, m):
        evidence += [dict(r._mapping) for r in (await session.execute(text(sql), params)).all()]
    return EvidenceExport(d, row, evidence, await source_loads(session, d.sources))
