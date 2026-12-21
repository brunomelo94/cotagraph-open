"""Neo4j v2 graph projection loader (P3-2, ADR-020, ADR-021, ADR-022).

Projects the PostgreSQL v2 relational truth into the managed v2 Neo4j namespace:
- (:Person {person_id, name, roles, camara_id, camara_ids, party, uf, house, houses})
- (:CollectiveAuthor {author_id, kind, name, display_name, uf, siop_code})
  for bancada, comissao, relator, unknown, and person_unresolved (never :Person)
- (:Beneficiary:Supplier {supplier_id, natural_key, cnpj, name, canonical_name, kind,
   payer_count, uf, municipality}) for CC-2 eligible suppliers (company, public_entity,
   airline_no_cnpj; never Banco do Brasil 00000000000191, unidentified, or individual_aggregate).
   Keeps the :Beneficiary label for compatibility and adds :Supplier; it never sets the pre-v2
   cnpj_cpf key (the legacy deputy graph that used it was removed in P3-7, retire_legacy_graph.py).
- One signed pair-aggregate [:SENT_AMENDMENT {value_brl, edge_count, by_type, types, years, ...}]
  per (author-node, supplier) pair after profile selection (profiles.yaml graph.amendment_pairs).
- One signed net pair-aggregate [:PAID_VIA_QUOTA {value_brl, expense_count, years, by_house, houses, ...}]
  per (person, supplier) pair. Mandate and chamber stay relational.

Six-step atomic rebuild algorithm:
1. Acquire session advisory lock 'v2_graph' and read Postgres v2 staging sets in REPEATABLE READ.
   Refuse with ReadModelStaleError before projection if active graph-eligible suppliers have NULL payer_count.
2. Compute exact node + relationship projection counts before any Neo4j write.
3. Refuse size-limited profiles (pix, free_tier) when projected nodes + relationships exceed
   profile.graph.budget (190,000) without touching the live Neo4j graph.
4. Ensure uniqueness constraints on :Person, :CollectiveAuthor, and :Supplier (IF NOT EXISTS),
   then replace only the managed v2 namespace inside an explicit Neo4j transaction.
5. Reconcile Neo4j node/relationship counts, signed BRL totals, per-type/per-house breakdowns,
   and CC-2 Banco/private exclusions against the Postgres projection before committing the
   Neo4j transaction (any mismatch or error rolls back so the prior graph stays live).
6. Publish the projection run in dataset_partition (source='v2_graph', partition_key='projection').

Run:
  python -m pipelines.v2_graph_loader [--profile free_tier]
  python -m pipelines.v2_graph_loader --report [--format markdown|json]
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
import json
import logging
import os
import sys
from typing import Any

from neo4j import Driver, GraphDatabase
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from pipelines.partition_load import (
    LoadInProgressError,
    PartitionResult,
    ReconciliationError,
    advisory_lock,
    log_partition,
)
from pipelines.profiles import AMENDMENT_TYPES, DataProfile, get_profile
from pipelines.v2_schema import make_engine

log = logging.getLogger("v2_graph_loader")

SOURCE = "v2_graph"
LOCK_NAME = "v2_graph"
DEFAULT_PARTITION_KEY = "projection"
BANCO_DO_BRASIL_CNPJ = "00000000000191"
ELIGIBLE_SUPPLIER_KINDS = ("company", "public_entity", "airline_no_cnpj")
QUOTA_HOUSES = ("camara", "senado")
REPORT_PROFILES = ("full", "pix", "free_tier")
BATCH_SIZE = 2000
# The newest year anchors a profile's graph window only once it has six complete months of data (month >= 7, July).
GRAPH_WINDOW_MIN_MONTH = 7

V2_CONSTRAINTS = (
    "CREATE CONSTRAINT v2_person_id IF NOT EXISTS FOR (p:Person) REQUIRE p.person_id IS UNIQUE",
    "CREATE CONSTRAINT v2_collective_author_id IF NOT EXISTS "
    "FOR (a:CollectiveAuthor) REQUIRE a.author_id IS UNIQUE",
    "CREATE CONSTRAINT v2_supplier_id IF NOT EXISTS FOR (s:Supplier) REQUIRE s.supplier_id IS UNIQUE",
    "CREATE CONSTRAINT v2_supplier_natural_key IF NOT EXISTS "
    "FOR (s:Supplier) REQUIRE s.natural_key IS UNIQUE",
    "CREATE CONSTRAINT v2_supplier_cnpj IF NOT EXISTS FOR (s:Supplier) REQUIRE s.cnpj IS UNIQUE",
)

V2_INDEXES = (
    "CREATE INDEX v2_person_camara_id IF NOT EXISTS FOR (p:Person) ON (p.camara_id)",
    "CREATE INDEX v2_supplier_kind IF NOT EXISTS FOR (s:Supplier) ON (s.kind)",
)


@dataclass(frozen=True)
class GraphScope:
    """Scopes Postgres fact queries and Neo4j v2 nodes (UNSCOPED in production, SENTINEL_SCOPE in tests)."""

    name: str
    is_sentinel: bool
    partition_key: str


UNSCOPED = GraphScope(name="production", is_sentinel=False, partition_key=DEFAULT_PARTITION_KEY)
SENTINEL_SCOPE = GraphScope(name="sentinel", is_sentinel=True, partition_key="TEST-projection")


@dataclass(frozen=True)
class PersonNode:
    person_id: int
    name: str
    roles: tuple[str, ...]
    camara_id: int | None
    camara_ids: tuple[int, ...]
    party: str | None
    uf: str | None
    house: str | None
    houses: tuple[str, ...]

    def to_cypher_row(self) -> dict[str, Any]:
        return {
            "person_id": self.person_id,
            "name": self.name,
            "roles": list(self.roles),
            "camara_id": self.camara_id,
            "camara_ids": list(self.camara_ids),
            "party": self.party,
            "uf": self.uf,
            "house": self.house,
            "houses": list(self.houses),
        }


@dataclass(frozen=True)
class CollectiveAuthorNode:
    author_id: int
    kind: str
    name: str
    display_name: str
    uf: str | None
    siop_code: str | None

    def to_cypher_row(self) -> dict[str, Any]:
        return {
            "author_id": self.author_id,
            "kind": self.kind,
            "name": self.name,
            "display_name": self.display_name,
            "uf": self.uf,
            "siop_code": self.siop_code,
        }


@dataclass(frozen=True)
class SupplierNode:
    supplier_id: int
    natural_key: str
    cnpj: str | None
    name: str
    canonical_name: str
    kind: str
    payer_count: int
    uf: str | None
    municipality: str | None

    def to_cypher_row(self) -> dict[str, Any]:
        return {
            "supplier_id": self.supplier_id,
            "natural_key": self.natural_key,
            "cnpj": self.cnpj,
            "name": self.name,
            "canonical_name": self.canonical_name,
            "kind": self.kind,
            "payer_count": self.payer_count,
            "uf": self.uf,
            "municipality": self.municipality,
        }


@dataclass(frozen=True)
class AmendmentEdge:
    author_kind: str  # 'person' | 'collective'
    author_id: int    # person_id when author_kind == 'person', else author.id
    supplier_id: int
    value_brl: Decimal
    edge_count: int
    by_type: dict[str, Decimal]
    years: tuple[int, ...]

    def to_cypher_row(self) -> dict[str, Any]:
        by_type_floats = {k: float(v) for k, v in sorted(self.by_type.items())}
        return {
            "author_id": self.author_id,
            "supplier_id": self.supplier_id,
            "value_brl": float(self.value_brl),
            "edge_count": self.edge_count,
            "by_type": json.dumps(by_type_floats, sort_keys=True),
            "types": sorted(self.by_type),
            "years": list(self.years),
            "finalidade_definida_brl": float(self.by_type.get("finalidade_definida", Decimal("0.00"))),
            "transferencia_especial_brl": float(self.by_type.get("transferencia_especial", Decimal("0.00"))),
            "bancada_brl": float(self.by_type.get("bancada", Decimal("0.00"))),
            "comissao_brl": float(self.by_type.get("comissao", Decimal("0.00"))),
            "relator_brl": float(self.by_type.get("relator", Decimal("0.00"))),
        }


@dataclass(frozen=True)
class QuotaEdge:
    person_id: int
    supplier_id: int
    value_brl: Decimal
    expense_count: int
    by_house: dict[str, Decimal]
    years: tuple[int, ...]

    def to_cypher_row(self) -> dict[str, Any]:
        by_house_floats = {k: float(v) for k, v in sorted(self.by_house.items())}
        return {
            "person_id": self.person_id,
            "supplier_id": self.supplier_id,
            "value_brl": float(self.value_brl),
            "expense_count": self.expense_count,
            "by_house": json.dumps(by_house_floats, sort_keys=True),
            "houses": sorted(self.by_house),
            "years": list(self.years),
            "camara_brl": float(self.by_house.get("camara", Decimal("0.00"))),
            "senado_brl": float(self.by_house.get("senado", Decimal("0.00"))),
        }


@dataclass(frozen=True)
class GraphProjection:
    profile_name: str
    budget: int | None
    persons: tuple[PersonNode, ...]
    collective_authors: tuple[CollectiveAuthorNode, ...]
    suppliers: tuple[SupplierNode, ...]
    amendment_edges: tuple[AmendmentEdge, ...]
    quota_edges: tuple[QuotaEdge, ...]
    # Calendar years the projection is limited to (profile graph.window); None = every year.
    window_years: tuple[int, ...] | None = None

    @property
    def person_count(self) -> int:
        return len(self.persons)

    @property
    def collective_author_count(self) -> int:
        return len(self.collective_authors)

    @property
    def supplier_count(self) -> int:
        return len(self.suppliers)

    @property
    def node_count(self) -> int:
        return len(self.persons) + len(self.collective_authors) + len(self.suppliers)

    @property
    def amendment_edge_count(self) -> int:
        return len(self.amendment_edges)

    @property
    def quota_edge_count(self) -> int:
        return len(self.quota_edges)

    @property
    def relationship_count(self) -> int:
        return len(self.amendment_edges) + len(self.quota_edges)

    @property
    def combined_count(self) -> int:
        return self.node_count + self.relationship_count

    @property
    def amendment_brl(self) -> Decimal:
        return sum((e.value_brl for e in self.amendment_edges), Decimal("0.00"))

    @property
    def quota_brl(self) -> Decimal:
        return sum((e.value_brl for e in self.quota_edges), Decimal("0.00"))

    @property
    def total_brl(self) -> Decimal:
        return self.amendment_brl + self.quota_brl

    @property
    def amendment_payment_count(self) -> int:
        return sum(e.edge_count for e in self.amendment_edges)

    @property
    def quota_expense_count(self) -> int:
        return sum(e.expense_count for e in self.quota_edges)

    @property
    def amendment_by_type(self) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = {t: Decimal("0.00") for t in AMENDMENT_TYPES}
        for edge in self.amendment_edges:
            for t, val in edge.by_type.items():
                totals[t] = totals.get(t, Decimal("0.00")) + val
        return {t: val for t, val in totals.items() if val != Decimal("0.00")}

    @property
    def quota_by_house(self) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = {h: Decimal("0.00") for h in QUOTA_HOUSES}
        for edge in self.quota_edges:
            for h, val in edge.by_house.items():
                totals[h] = totals.get(h, Decimal("0.00")) + val
        return {h: val for h, val in totals.items() if val != Decimal("0.00")}

    def effective_budget(self, budget_override: int | None = None) -> int | None:
        return budget_override if budget_override is not None else self.budget

    def exceeds_budget(
        self,
        *,
        budget: int | None = None,
    ) -> bool:
        limit = self.effective_budget(budget)
        return limit is not None and self.combined_count > limit

    def fits_budget(
        self,
        *,
        budget: int | None = None,
    ) -> bool:
        return not self.exceeds_budget(budget=budget)

    def stats(
        self,
        *,
        budget: int | None = None,
    ) -> dict[str, Any]:
        eff_budget = self.effective_budget(budget)
        return {
            "profile": self.profile_name,
            "window_years": list(self.window_years) if self.window_years is not None else None,
            "person_nodes": self.person_count,
            "collective_author_nodes": self.collective_author_count,
            "supplier_nodes": self.supplier_count,
            "total_nodes": self.node_count,
            "sent_amendment_rels": self.amendment_edge_count,
            "paid_via_quota_rels": self.quota_edge_count,
            "total_rels": self.relationship_count,
            "combined_count": self.combined_count,
            "amendment_payment_count": self.amendment_payment_count,
            "quota_expense_count": self.quota_expense_count,
            "amendment_brl": str(self.amendment_brl),
            "quota_brl": str(self.quota_brl),
            "total_brl": str(self.total_brl),
            "budget": eff_budget,
            "fits_budget": self.fits_budget(budget=budget),
        }

    def diff_against_full(self, full: GraphProjection) -> dict[str, Any]:
        """Compute excluded node/relationship counts by kind and amendment type and BRL vs full."""
        kept_author_ids = {a.author_id for a in self.collective_authors}
        excluded_authors_by_kind: dict[str, int] = {
            k: 0 for k in ("bancada", "comissao", "relator", "unknown", "person_unresolved")
        }
        for a in full.collective_authors:
            if a.author_id not in kept_author_ids:
                excluded_authors_by_kind[a.kind] = excluded_authors_by_kind.get(a.kind, 0) + 1

        kept_supplier_ids = {s.supplier_id for s in self.suppliers}
        excluded_suppliers_by_kind: dict[str, int] = {
            k: 0 for k in ("company", "public_entity", "airline_no_cnpj")
        }
        for s in full.suppliers:
            if s.supplier_id not in kept_supplier_ids:
                excluded_suppliers_by_kind[s.kind] = excluded_suppliers_by_kind.get(s.kind, 0) + 1

        full_by_type = full.amendment_by_type
        self_by_type = self.amendment_by_type
        excluded_amendment_by_type: dict[str, dict[str, Any]] = {}
        for t in AMENDMENT_TYPES:
            full_pairs_t = sum(
                1 for e in full.amendment_edges if e.by_type.get(t, Decimal("0.00")) != Decimal("0.00")
            )
            self_pairs_t = sum(
                1 for e in self.amendment_edges if e.by_type.get(t, Decimal("0.00")) != Decimal("0.00")
            )
            excl_brl_t = (
                full_by_type.get(t, Decimal("0.00")) - self_by_type.get(t, Decimal("0.00"))
            ).quantize(Decimal("0.01"))
            excluded_amendment_by_type[t] = {
                "excluded_pairs": full_pairs_t - self_pairs_t,
                "excluded_brl": str(excl_brl_t),
            }

        return {
            "excluded_person_nodes": full.person_count - self.person_count,
            "excluded_collective_author_nodes": full.collective_author_count - self.collective_author_count,
            "excluded_collective_authors_by_kind": excluded_authors_by_kind,
            "excluded_supplier_nodes": full.supplier_count - self.supplier_count,
            "excluded_suppliers_by_kind": excluded_suppliers_by_kind,
            "excluded_total_nodes": full.node_count - self.node_count,
            "excluded_sent_amendment_rels": full.amendment_edge_count - self.amendment_edge_count,
            "excluded_amendment_payment_count": full.amendment_payment_count - self.amendment_payment_count,
            "excluded_amendment_brl": str(
                (full.amendment_brl - self.amendment_brl).quantize(Decimal("0.01"))
            ),
            "excluded_amendment_by_type": excluded_amendment_by_type,
            "excluded_paid_via_quota_rels": full.quota_edge_count - self.quota_edge_count,
            "excluded_quota_expense_count": full.quota_expense_count - self.quota_expense_count,
            "excluded_quota_brl": str((full.quota_brl - self.quota_brl).quantize(Decimal("0.01"))),
            "excluded_total_rels": full.relationship_count - self.relationship_count,
            "excluded_combined_count": full.combined_count - self.combined_count,
            "excluded_total_brl": str((full.total_brl - self.total_brl).quantize(Decimal("0.01"))),
        }


class GraphBudgetExceededError(Exception):
    """Projected graph exceeds the profile's budget cap; refused before touching Neo4j."""

    def __init__(
        self,
        message: str,
        *,
        projection: GraphProjection,
        result: PartitionResult | None = None,
    ) -> None:
        super().__init__(message)
        self.projection = projection
        self.result = result


class ReadModelStaleError(Exception):
    """supplier_totals is stale: at least one graph-eligible supplier has NULL payer_count."""

    def __init__(
        self,
        message: str,
        *,
        stale_supplier_ids: tuple[int, ...] = (),
        result: PartitionResult | None = None,
    ) -> None:
        super().__init__(message)
        self.stale_supplier_ids = stale_supplier_ids
        self.result = result


def parse_json_map(raw: str | Mapping[str, Any] | None) -> dict[str, float]:
    """Decode a relationship's by_type or by_house JSON string (or dict) into {key: float}."""
    if raw is None:
        return {}
    data = json.loads(raw) if isinstance(raw, str) else dict(raw)
    return {str(k): float(v) for k, v in data.items()}


def make_neo4j_driver(
    uri: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> Driver:
    resolved_uri = uri or os.environ.get("NEO4J_URI", "bolt://neo4j:7687")
    resolved_user = user or os.environ.get("NEO4J_USER", "neo4j")
    resolved_password = password or os.environ.get("NEO4J_PASSWORD", "localdev_only")
    return GraphDatabase.driver(resolved_uri, auth=(resolved_user, resolved_password))


def _centavos(value: Decimal) -> int:
    return int((value * 100).to_integral_exact())


def _pair_matches_graph_rule(
    profile: DataProfile, total_val: Decimal, type_map: Mapping[str, Decimal]
) -> bool:
    rule = profile.graph
    if rule.all_pairs:
        return True
    if rule.always_types and (set(type_map) & rule.always_types):
        return True
    if rule.min_total_brl is not None and total_val >= rule.min_total_brl:
        return True
    return False


def select_window_years(
    data_month_by_year: Mapping[int, int | None],
    latest_years: int,
    *,
    min_month: int = GRAPH_WINDOW_MIN_MONTH,
) -> tuple[int, ...]:
    """Pick the window's calendar years from {year: latest month (1-12) with loaded data}.

    Rule (ADR-022 amendment, CC-6): the newest year present anchors the window only once it has six
    complete months of data (data month >= `min_month`, month 7 / July); while it is younger the window
    anchors on the previous year present instead (Nov 2026 -> 2026; Jan-Jun 2027 -> 2026; from Jul 2027 -> 2027).
    With a younger newest year and no earlier year there is nothing to fall back to, so it is kept. The
    window is then the `latest_years` most recent distinct years counting back from the anchor; a year
    with no month information has data month 0.
    """
    years = sorted(data_month_by_year, reverse=True)
    if len(years) > 1 and (data_month_by_year[years[0]] or 0) < min_month:
        years = years[1:]
    return tuple(sorted(years[:latest_years]))


def graph_window_years(
    conn: Connection,
    profile: DataProfile,
    *,
    scope: GraphScope = UNSCOPED,
) -> tuple[int, ...] | None:
    """The calendar years the profile's graph window keeps, or None when it has no window.

    The profile's `graph.window.latest_years` (N) most recent distinct years present in the loaded
    amendment payments of the profile's types (by payment month) and quota expenses, anchored by
    `select_window_years` (the newest year counts only once its data month >= 7, having six complete
    months; Nov 2026 -> 2026; Jan-Jun 2027 -> 2026; from Jul 2027 -> 2027). Resolved at every
    rebuild, so the window follows the data instead of naming a year (ADR-022, CC-6). The data month
    of a year is the largest month with a loaded amendment payment (`payment_month`) or quota
    expense (`quota_expense.month`, else the month of `expense_date`).
    """
    n = profile.graph.window_latest_years
    if n is None:
        return None
    amendment_scope = (
        "p.source_file LIKE 'TEST-%' AND a.year = 2099" if scope.is_sentinel else "TRUE"
    )
    quota_scope = "q.source_file LIKE 'TEST-%'" if scope.is_sentinel else "TRUE"
    rows = conn.execute(
        text(f"""
            SELECT y, max(m) AS data_month FROM (
                SELECT extract(year FROM p.payment_month)::integer AS y,
                       extract(month FROM p.payment_month)::integer AS m
                FROM amendment_payment p
                JOIN amendment a ON a.id = p.amendment_id
                WHERE p.type = ANY(:amendment_types) AND {amendment_scope}
                UNION ALL
                SELECT q.year AS y,
                       coalesce(q.month, extract(month FROM q.expense_date))::integer AS m
                FROM quota_expense q WHERE {quota_scope}
            ) facts
            GROUP BY y
        """),
        {"amendment_types": sorted(profile.amendment_types)},
    ).all()
    return select_window_years(
        {int(r.y): (int(r.data_month) if r.data_month is not None else None) for r in rows}, n
    )


def _project_amendment_edges(
    conn: Connection,
    profile: DataProfile,
    *,
    scope: GraphScope,
    window_years: Sequence[int] | None = None,
) -> tuple[AmendmentEdge, ...]:
    if not profile.amendment_types:
        return ()
    if window_years is not None and not window_years:
        return ()
    scope_where = (
        "p.source_file LIKE 'TEST-%' AND a.year = 2099"
        if scope.is_sentinel
        else "TRUE"
    )
    window_where = (
        "extract(year FROM p.payment_month)::integer = ANY(:window_years)"
        if window_years is not None
        else "TRUE"
    )
    rows = conn.execute(
        text(f"""
            SELECT CASE WHEN au.person_id IS NOT NULL THEN 'person' ELSE 'collective' END AS author_kind,
                   CASE WHEN au.person_id IS NOT NULL THEN au.person_id ELSE au.id END AS author_id,
                   p.beneficiary_supplier_id AS supplier_id,
                   p.type AS amendment_type,
                   sum(p.value_brl)::numeric(18, 2) AS value_brl,
                   count(*)::bigint AS edge_count,
                   array_agg(DISTINCT extract(year FROM p.payment_month)::integer
                             ORDER BY extract(year FROM p.payment_month)::integer) AS years
            FROM amendment_payment p
            JOIN amendment a ON a.id = p.amendment_id
            JOIN author au ON au.id = a.author_id
            JOIN supplier s ON s.id = p.beneficiary_supplier_id
            WHERE supplier_graph_eligible(s.kind, s.cnpj)
              AND p.type = ANY(:amendment_types)
              AND {scope_where}
              AND {window_where}
            GROUP BY 1, 2, 3, 4
            ORDER BY 1, 2, 3, 4
        """),
        {"amendment_types": sorted(profile.amendment_types), "window_years": list(window_years or ())},
    ).all()

    by_pair_type: dict[tuple[str, int, int], dict[str, Decimal]] = defaultdict(dict)
    by_pair_count: dict[tuple[str, int, int], int] = defaultdict(int)
    by_pair_years: dict[tuple[str, int, int], set[int]] = defaultdict(set)
    for row in rows:
        key = (row.author_kind, int(row.author_id), int(row.supplier_id))
        by_pair_type[key][row.amendment_type] = Decimal(row.value_brl).quantize(Decimal("0.01"))
        by_pair_count[key] += int(row.edge_count)
        by_pair_years[key].update(int(y) for y in row.years)

    edges: list[AmendmentEdge] = []
    for key in sorted(by_pair_type):
        author_kind, author_id, supplier_id = key
        type_map = dict(sorted(by_pair_type[key].items()))
        total_val = sum(type_map.values(), Decimal("0.00")).quantize(Decimal("0.01"))
        if not _pair_matches_graph_rule(profile, total_val, type_map):
            continue
        edges.append(
            AmendmentEdge(
                author_kind=author_kind,
                author_id=author_id,
                supplier_id=supplier_id,
                value_brl=total_val,
                edge_count=by_pair_count[key],
                by_type=type_map,
                years=tuple(sorted(by_pair_years[key])),
            )
        )
    return tuple(edges)


def _project_quota_edges(
    conn: Connection,
    *,
    scope: GraphScope,
    window_years: Sequence[int] | None = None,
) -> tuple[QuotaEdge, ...]:
    if window_years is not None and not window_years:
        return ()
    scope_where = "q.source_file LIKE 'TEST-%'" if scope.is_sentinel else "TRUE"
    window_where = "q.year = ANY(:window_years)" if window_years is not None else "TRUE"
    rows = conn.execute(
        text(f"""
            SELECT m.person_id AS person_id,
                   q.supplier_id AS supplier_id,
                   q.house AS house,
                   sum(q.net_brl)::numeric(18, 2) AS value_brl,
                   count(*)::bigint AS expense_count,
                   array_agg(DISTINCT q.year ORDER BY q.year) AS years
            FROM quota_expense q
            JOIN mandate m ON m.id = q.mandate_id
            JOIN supplier s ON s.id = q.supplier_id
            WHERE supplier_graph_eligible(s.kind, s.cnpj)
              AND {scope_where}
              AND {window_where}
            GROUP BY m.person_id, q.supplier_id, q.house
            ORDER BY m.person_id, q.supplier_id, q.house
        """),
        {"window_years": list(window_years or ())},
    ).all()

    by_pair_house: dict[tuple[int, int], dict[str, Decimal]] = defaultdict(dict)
    by_pair_count: dict[tuple[int, int], int] = defaultdict(int)
    by_pair_years: dict[tuple[int, int], set[int]] = defaultdict(set)
    for row in rows:
        key = (int(row.person_id), int(row.supplier_id))
        by_pair_house[key][row.house] = Decimal(row.value_brl).quantize(Decimal("0.01"))
        by_pair_count[key] += int(row.expense_count)
        by_pair_years[key].update(int(y) for y in row.years)

    edges: list[QuotaEdge] = []
    for key in sorted(by_pair_house):
        person_id, supplier_id = key
        house_map = dict(sorted(by_pair_house[key].items()))
        total_val = sum(house_map.values(), Decimal("0.00")).quantize(Decimal("0.01"))
        edges.append(
            QuotaEdge(
                person_id=person_id,
                supplier_id=supplier_id,
                value_brl=total_val,
                expense_count=by_pair_count[key],
                by_house=house_map,
                years=tuple(sorted(by_pair_years[key])),
            )
        )
    return tuple(edges)


def _fetch_persons(conn: Connection, person_ids: Sequence[int]) -> tuple[PersonNode, ...]:
    if not person_ids:
        return ()
    rows = conn.execute(
        text("""
            WITH latest_mandate AS (
                SELECT DISTINCT ON (m.person_id)
                       m.person_id, m.house, m.party, m.uf, m.display_name
                FROM mandate m
                WHERE m.person_id = ANY(:person_ids)
                ORDER BY m.person_id, m.start_date DESC NULLS LAST, m.legislature DESC, m.id DESC
            ), mandate_houses AS (
                SELECT person_id, array_agg(DISTINCT house ORDER BY house) AS houses
                FROM mandate
                WHERE person_id = ANY(:person_ids)
                GROUP BY person_id
            ), author_roles AS (
                SELECT person_id, array_agg(DISTINCT kind ORDER BY kind) AS kinds
                FROM author
                WHERE person_id = ANY(:person_ids) AND kind IN ('deputy', 'senator')
                GROUP BY person_id
            ), camara_ids AS (
                SELECT person_id, array_agg(DISTINCT cid ORDER BY cid) AS cids
                FROM (
                    SELECT person_id, source_id::integer AS cid
                    FROM person_identity
                    WHERE person_id = ANY(:person_ids) AND source = 'camara' AND source_id ~ '^[0-9]+$'
                    UNION
                    SELECT person_id, house_member_id::integer AS cid
                    FROM mandate
                    WHERE person_id = ANY(:person_ids) AND house = 'camara' AND house_member_id ~ '^[0-9]+$'
                ) c
                GROUP BY person_id
            )
            SELECT p.id AS person_id,
                   coalesce(pcm.display_name, lm.display_name, p.display_name) AS name,
                   coalesce(pcm.party, lm.party) AS party,
                   coalesce(pcm.uf, lm.uf) AS uf,
                   coalesce(pcm.house, lm.house) AS house,
                   coalesce(pcm.houses, mh.houses, '{}') AS houses,
                   coalesce(ar.kinds, '{}') AS author_kinds,
                   coalesce(ci.cids, '{}') AS camara_ids
            FROM person p
            LEFT JOIN person_current_mandate pcm ON pcm.person_id = p.id
            LEFT JOIN latest_mandate lm ON lm.person_id = p.id
            LEFT JOIN mandate_houses mh ON mh.person_id = p.id
            LEFT JOIN author_roles ar ON ar.person_id = p.id
            LEFT JOIN camara_ids ci ON ci.person_id = p.id
            WHERE p.id = ANY(:person_ids)
            ORDER BY p.id
        """),
        {"person_ids": list(person_ids)},
    ).all()

    nodes: list[PersonNode] = []
    for row in rows:
        houses = tuple(row.houses or ())
        author_kinds = set(row.author_kinds or ())
        roles: set[str] = set()
        if "camara" in houses or "deputy" in author_kinds:
            roles.add("deputy")
        if "senado" in houses or "senator" in author_kinds:
            roles.add("senator")
        cids = tuple(int(c) for c in (row.camara_ids or ()))
        nodes.append(
            PersonNode(
                person_id=int(row.person_id),
                name=row.name,
                roles=tuple(sorted(roles)),
                camara_id=cids[-1] if cids else None,
                camara_ids=cids,
                party=row.party,
                uf=row.uf,
                house=row.house,
                houses=houses,
            )
        )
    return tuple(nodes)


def _fetch_collective_authors(
    conn: Connection, author_ids: Sequence[int]
) -> tuple[CollectiveAuthorNode, ...]:
    if not author_ids:
        return ()
    rows = conn.execute(
        text("""
            SELECT id AS author_id, kind, display_name, uf, siop_code
            FROM author
            WHERE id = ANY(:author_ids) AND person_id IS NULL
            ORDER BY id
        """),
        {"author_ids": list(author_ids)},
    ).all()
    return tuple(
        CollectiveAuthorNode(
            author_id=int(r.author_id),
            kind=r.kind,
            name=r.display_name,
            display_name=r.display_name,
            uf=r.uf,
            siop_code=r.siop_code,
        )
        for r in rows
    )


def check_read_model_freshness(conn: Connection, *, scope: GraphScope = UNSCOPED) -> None:
    """Refuse before projection when any active graph-eligible supplier lacks a fresh payer_count."""
    am_scope = "p.source_file LIKE 'TEST-%'" if scope.is_sentinel else "TRUE"
    q_scope = "q.source_file LIKE 'TEST-%'" if scope.is_sentinel else "TRUE"
    rows = conn.execute(
        text(f"""
            SELECT s.id AS supplier_id
            FROM supplier s
            JOIN (
                SELECT p.beneficiary_supplier_id AS supplier_id
                FROM amendment_payment p
                WHERE {am_scope}
                UNION
                SELECT q.supplier_id
                FROM quota_expense q
                WHERE {q_scope}
            ) active ON active.supplier_id = s.id
            LEFT JOIN supplier_totals st ON st.supplier_id = s.id
            WHERE supplier_graph_eligible(s.kind, s.cnpj)
              AND st.payer_count IS NULL
            ORDER BY s.id
        """)
    ).all()
    if rows:
        stale_ids = tuple(int(r.supplier_id) for r in rows)
        raise ReadModelStaleError(
            f"Read model is stale: {len(stale_ids)} graph-eligible supplier(s) "
            f"(IDs: {list(stale_ids[:5])}) have NULL payer_count in supplier_totals. "
            "Run 'make read-model-v2' first to refresh the read model before rebuilding the graph.",
            stale_supplier_ids=stale_ids,
        )


def _fetch_suppliers(conn: Connection, supplier_ids: Sequence[int]) -> tuple[SupplierNode, ...]:
    if not supplier_ids:
        return ()
    rows = conn.execute(
        text("""
            SELECT s.id AS supplier_id,
                   s.natural_key,
                   s.cnpj,
                   coalesce(st.name, supplier_display_name(s.canonical_name)) AS name,
                   s.canonical_name,
                   s.kind,
                   st.payer_count::integer AS payer_count,
                   s.uf,
                   s.municipality
            FROM supplier s
            LEFT JOIN supplier_totals st ON st.supplier_id = s.id
            WHERE s.id = ANY(:supplier_ids)
              AND supplier_graph_eligible(s.kind, s.cnpj)
            ORDER BY s.id
        """),
        {"supplier_ids": list(supplier_ids)},
    ).all()
    stale_ids = [int(r.supplier_id) for r in rows if r.payer_count is None]
    if stale_ids:
        raise ReadModelStaleError(
            f"Read model is stale: {len(stale_ids)} graph-eligible supplier(s) "
            f"(IDs: {stale_ids[:5]}) have NULL payer_count in supplier_totals. "
            "Run 'make read-model-v2' first to refresh the read model before rebuilding the graph.",
            stale_supplier_ids=tuple(stale_ids),
        )
    return tuple(
        SupplierNode(
            supplier_id=int(r.supplier_id),
            natural_key=r.natural_key,
            cnpj=r.cnpj,
            name=r.name,
            canonical_name=r.canonical_name,
            kind=r.kind,
            payer_count=int(r.payer_count),
            uf=r.uf,
            municipality=r.municipality,
        )
        for r in rows
    )


def project_v2_graph(
    conn: Connection,
    profile: DataProfile,
    *,
    scope: GraphScope = UNSCOPED,
) -> GraphProjection:
    """Compute the exact v2 graph projection (nodes + edges) from PostgreSQL v2 tables."""
    window_years = graph_window_years(conn, profile, scope=scope)
    amendment_edges = _project_amendment_edges(conn, profile, scope=scope, window_years=window_years)
    quota_edges = _project_quota_edges(conn, scope=scope, window_years=window_years)

    person_ids = sorted(
        {e.author_id for e in amendment_edges if e.author_kind == "person"}
        | {e.person_id for e in quota_edges}
    )
    collective_author_ids = sorted(
        {e.author_id for e in amendment_edges if e.author_kind == "collective"}
    )
    supplier_ids = sorted(
        {e.supplier_id for e in amendment_edges}
        | {e.supplier_id for e in quota_edges}
    )

    persons = _fetch_persons(conn, person_ids)
    collective_authors = _fetch_collective_authors(conn, collective_author_ids)
    suppliers = _fetch_suppliers(conn, supplier_ids)

    return GraphProjection(
        profile_name=profile.name,
        budget=profile.graph.budget,
        persons=persons,
        collective_authors=collective_authors,
        suppliers=suppliers,
        amendment_edges=amendment_edges,
        quota_edges=quota_edges,
        window_years=window_years,
    )


def project_all_profiles(
    engine: Engine,
    profile_names: Sequence[str] = REPORT_PROFILES,
    *,
    scope: GraphScope = UNSCOPED,
) -> dict[str, GraphProjection]:
    """Compute exact projections for each named profile in a single REPEATABLE READ snapshot."""
    profiles = [get_profile(name) for name in profile_names]
    out: dict[str, GraphProjection] = {}
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        with conn.begin():
            check_read_model_freshness(conn, scope=scope)
            for prof in profiles:
                out[prof.name] = project_v2_graph(conn, prof, scope=scope)
    return out


def format_projection_report(
    projections: Mapping[str, GraphProjection],
    *,
    fmt: str = "markdown",
) -> str:
    """Render the projection report for full / pix / free_tier as Markdown or JSON."""
    full_proj = projections.get("full")
    if fmt == "json":
        payload: dict[str, dict[str, Any]] = {}
        for name, proj in projections.items():
            entry = proj.stats()
            if full_proj is not None and name != "full":
                entry["excluded_vs_full"] = proj.diff_against_full(full_proj)
            payload[name] = entry
        return json.dumps(payload, indent=2)
    lines = [
        "| Profile | `:Person` | `:CollectiveAuthor` | `:Beneficiary:Supplier` | Total Nodes | `[:SENT_AMENDMENT]` | `[:PAID_VIA_QUOTA]` | Total Rels | Combined (Nodes + Rels) | Budget | Fits Budget | Window |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|---|",
    ]
    for name, proj in projections.items():
        budget_str = f"{proj.budget:,}" if proj.budget is not None else "unlimited"
        fits = "yes" if proj.fits_budget() else "no"
        window_str = ", ".join(map(str, proj.window_years)) if proj.window_years is not None else "all years"
        lines.append(
            f"| `{name}` | {proj.person_count:,} | {proj.collective_author_count:,} | "
            f"{proj.supplier_count:,} | **{proj.node_count:,}** | "
            f"{proj.amendment_edge_count:,} | {proj.quota_edge_count:,} | "
            f"**{proj.relationship_count:,}** | **{proj.combined_count:,}** | {budget_str} | {fits} | {window_str} |"
        )
    if full_proj is not None:
        limited = [(name, proj) for name, proj in projections.items() if name != "full"]
        if limited:
            lines.extend(
                [
                    "",
                    "### Excluded vs `full` (what a visitor does not see in the graph)",
                ]
            )
            for name, proj in limited:
                diff = proj.diff_against_full(full_proj)
                ca_kinds = diff["excluded_collective_authors_by_kind"]
                sup_kinds = diff["excluded_suppliers_by_kind"]
                am_types = diff["excluded_amendment_by_type"]
                lines.append(
                    f"- **`{name}` vs `full`:** excludes **{diff['excluded_total_nodes']:,} nodes** "
                    f"(`{diff['excluded_person_nodes']:,}` `:Person`; "
                    f"`{diff['excluded_collective_author_nodes']:,}` `:CollectiveAuthor` — "
                    f"`bancada`: {ca_kinds['bancada']:,}, `comissao`: {ca_kinds['comissao']:,}, "
                    f"`relator`: {ca_kinds['relator']:,}, `unknown`: {ca_kinds['unknown']:,}, "
                    f"`person_unresolved`: {ca_kinds['person_unresolved']:,}; "
                    f"`{diff['excluded_supplier_nodes']:,}` `:Beneficiary:Supplier` — "
                    f"`company`: {sup_kinds['company']:,}, `public_entity`: {sup_kinds['public_entity']:,}, "
                    f"`airline_no_cnpj`: {sup_kinds['airline_no_cnpj']:,}) and "
                    f"**{diff['excluded_total_rels']:,} relationships** "
                    f"(`{diff['excluded_sent_amendment_rels']:,}` `[:SENT_AMENDMENT]` pairs / "
                    f"`{diff['excluded_amendment_payment_count']:,}` payment rows = "
                    f"**R$ {Decimal(diff['excluded_amendment_brl']):,.2f}**; "
                    f"`{diff['excluded_paid_via_quota_rels']:,}` `[:PAID_VIA_QUOTA]` pairs / "
                    f"`{diff['excluded_quota_expense_count']:,}` expense rows = "
                    f"**R$ {Decimal(diff['excluded_quota_brl']):,.2f}**), totaling "
                    f"**R$ {Decimal(diff['excluded_total_brl']):,.2f}** excluded from the graph:"
                )
                for t in AMENDMENT_TYPES:
                    t_diff = am_types[t]
                    lines.append(
                        f"  - `{t}`: `{t_diff['excluded_pairs']:,}` pairs / "
                        f"**R$ {Decimal(t_diff['excluded_brl']):,.2f}**"
                    )
    return "\n".join(lines)


def ensure_v2_constraints(session: Any) -> None:
    """Create v2 uniqueness constraints and supporting indexes (idempotent IF NOT EXISTS)."""
    for ddl in (*V2_CONSTRAINTS, *V2_INDEXES):
        session.run(ddl).consume()


def _write_projection_tx(
    tx: Any,
    projection: GraphProjection,
    *,
    scope: GraphScope,
) -> None:
    is_sentinel = scope.is_sentinel
    keep_person_ids = [p.person_id for p in projection.persons]
    keep_author_ids = [a.author_id for a in projection.collective_authors]
    keep_supplier_ids = [s.supplier_id for s in projection.suppliers]

    tx.run(
        """
        MATCH (n:Person)
        WHERE (coalesce(n.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
          AND NOT n.person_id IN $keep_ids
        DETACH DELETE n
        """,
        is_sentinel=is_sentinel,
        keep_ids=keep_person_ids,
    ).consume()
    tx.run(
        """
        MATCH (n:CollectiveAuthor)
        WHERE (coalesce(n.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
          AND NOT n.author_id IN $keep_ids
        DETACH DELETE n
        """,
        is_sentinel=is_sentinel,
        keep_ids=keep_author_ids,
    ).consume()
    tx.run(
        """
        MATCH (n:Supplier)
        WHERE (coalesce(n.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
          AND NOT n.supplier_id IN $keep_ids
        DETACH DELETE n
        """,
        is_sentinel=is_sentinel,
        keep_ids=keep_supplier_ids,
    ).consume()
    tx.run(
        """
        MATCH (src)-[r:SENT_AMENDMENT]->(s:Supplier)
        WHERE (src:Person OR src:CollectiveAuthor)
          AND (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
        DELETE r
        """,
        is_sentinel=is_sentinel,
    ).consume()
    tx.run(
        """
        MATCH (:Person)-[r:PAID_VIA_QUOTA]->(s:Supplier)
        WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
        DELETE r
        """,
        is_sentinel=is_sentinel,
    ).consume()

    person_rows = [p.to_cypher_row() for p in projection.persons]
    for start in range(0, len(person_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MERGE (p:Person {person_id: row.person_id})
            SET p = {
                person_id: row.person_id,
                name: row.name,
                roles: row.roles,
                camara_id: row.camara_id,
                camara_ids: row.camara_ids,
                party: row.party,
                uf: row.uf,
                house: row.house,
                houses: row.houses
            }
            """,
            rows=person_rows[start : start + BATCH_SIZE],
        ).consume()

    collective_rows = [a.to_cypher_row() for a in projection.collective_authors]
    for start in range(0, len(collective_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MERGE (a:CollectiveAuthor {author_id: row.author_id})
            SET a = {
                author_id: row.author_id,
                kind: row.kind,
                name: row.name,
                display_name: row.display_name,
                uf: row.uf,
                siop_code: row.siop_code
            }
            """,
            rows=collective_rows[start : start + BATCH_SIZE],
        ).consume()

    supplier_rows = [s.to_cypher_row() for s in projection.suppliers]
    for start in range(0, len(supplier_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MERGE (s:Supplier {supplier_id: row.supplier_id})
            SET s:Beneficiary,
                s = {
                    supplier_id: row.supplier_id,
                    natural_key: row.natural_key,
                    cnpj: row.cnpj,
                    name: row.name,
                    canonical_name: row.canonical_name,
                    kind: row.kind,
                    payer_count: row.payer_count,
                    uf: row.uf,
                    municipality: row.municipality
                }
            """,
            rows=supplier_rows[start : start + BATCH_SIZE],
        ).consume()

    person_amendment_rows = [
        e.to_cypher_row() for e in projection.amendment_edges if e.author_kind == "person"
    ]
    for start in range(0, len(person_amendment_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (p:Person {person_id: row.author_id})
            MATCH (s:Supplier {supplier_id: row.supplier_id})
            CREATE (p)-[:SENT_AMENDMENT {
                value_brl: row.value_brl,
                edge_count: row.edge_count,
                by_type: row.by_type,
                types: row.types,
                years: row.years,
                finalidade_definida_brl: row.finalidade_definida_brl,
                transferencia_especial_brl: row.transferencia_especial_brl,
                bancada_brl: row.bancada_brl,
                comissao_brl: row.comissao_brl,
                relator_brl: row.relator_brl
            }]->(s)
            """,
            rows=person_amendment_rows[start : start + BATCH_SIZE],
        ).consume()

    collective_amendment_rows = [
        e.to_cypher_row() for e in projection.amendment_edges if e.author_kind == "collective"
    ]
    for start in range(0, len(collective_amendment_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (a:CollectiveAuthor {author_id: row.author_id})
            MATCH (s:Supplier {supplier_id: row.supplier_id})
            CREATE (a)-[:SENT_AMENDMENT {
                value_brl: row.value_brl,
                edge_count: row.edge_count,
                by_type: row.by_type,
                types: row.types,
                years: row.years,
                finalidade_definida_brl: row.finalidade_definida_brl,
                transferencia_especial_brl: row.transferencia_especial_brl,
                bancada_brl: row.bancada_brl,
                comissao_brl: row.comissao_brl,
                relator_brl: row.relator_brl
            }]->(s)
            """,
            rows=collective_amendment_rows[start : start + BATCH_SIZE],
        ).consume()

    quota_rows = [e.to_cypher_row() for e in projection.quota_edges]
    for start in range(0, len(quota_rows), BATCH_SIZE):
        tx.run(
            """
            UNWIND $rows AS row
            MATCH (p:Person {person_id: row.person_id})
            MATCH (s:Supplier {supplier_id: row.supplier_id})
            CREATE (p)-[:PAID_VIA_QUOTA {
                value_brl: row.value_brl,
                expense_count: row.expense_count,
                by_house: row.by_house,
                houses: row.houses,
                years: row.years,
                camara_brl: row.camara_brl,
                senado_brl: row.senado_brl
            }]->(s)
            """,
            rows=quota_rows[start : start + BATCH_SIZE],
        ).consume()


def reconcile_v2_graph(
    tx: Any,
    projection: GraphProjection,
    *,
    scope: GraphScope = UNSCOPED,
) -> dict[str, int]:
    """Verify Neo4j v2 counts, signed centavos totals, breakdowns, and CC-2 exclusions against projection."""
    is_sentinel = scope.is_sentinel
    node_rec = tx.run(
        """
        RETURN
            count { MATCH (p:Person) WHERE (coalesce(p.name, '') STARTS WITH 'ZZTEST') = $is_sentinel } AS persons,
            count { MATCH (a:CollectiveAuthor) WHERE (coalesce(a.name, '') STARTS WITH 'ZZTEST') = $is_sentinel } AS collective_authors,
            count { MATCH (s:Beneficiary:Supplier) WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel } AS suppliers,
            count { MATCH (s:Supplier) WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel AND NOT s:Beneficiary } AS unlabelled_suppliers,
            count { MATCH (s:Supplier) WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel AND s.cnpj = $bb_cnpj } AS banco_do_brasil,
            count { MATCH (s:Supplier) WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel AND NOT s.kind IN $eligible_kinds } AS ineligible_suppliers,
            count { MATCH (p:Person) WHERE (coalesce(p.name, '') STARTS WITH 'ZZTEST') = $is_sentinel AND p.person_id IS NULL } AS unresolved_persons
        """,
        is_sentinel=is_sentinel,
        bb_cnpj=BANCO_DO_BRASIL_CNPJ,
        eligible_kinds=list(ELIGIBLE_SUPPLIER_KINDS),
    ).single()

    if node_rec["banco_do_brasil"] != 0:
        raise ReconciliationError(
            f"Neo4j contains {node_rec['banco_do_brasil']} Banco do Brasil (:Supplier) node(s)"
        )
    if node_rec["ineligible_suppliers"] != 0:
        raise ReconciliationError(
            f"Neo4j contains {node_rec['ineligible_suppliers']} ineligible (:Supplier) node(s)"
        )
    if node_rec["unlabelled_suppliers"] != 0:
        raise ReconciliationError(
            f"Neo4j contains {node_rec['unlabelled_suppliers']} :Supplier node(s) missing :Beneficiary label"
        )
    if node_rec["unresolved_persons"] != 0:
        raise ReconciliationError(
            f"Neo4j contains {node_rec['unresolved_persons']} :Person node(s) with NULL person_id"
        )

    expected_nodes = (
        projection.person_count,
        projection.collective_author_count,
        projection.supplier_count,
    )
    actual_nodes = (
        int(node_rec["persons"]),
        int(node_rec["collective_authors"]),
        int(node_rec["suppliers"]),
    )
    if actual_nodes != expected_nodes:
        raise ReconciliationError(
            f"Neo4j node counts (Person, CollectiveAuthor, Supplier) = {actual_nodes} "
            f"!= projected {expected_nodes}"
        )

    am_rec = tx.run(
        """
        MATCH (src)-[r:SENT_AMENDMENT]->(s:Supplier)
        WHERE (src:Person OR src:CollectiveAuthor)
          AND (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
        RETURN count(r) AS rel_count,
               coalesce(sum(r.edge_count), 0) AS payment_count,
               coalesce(sum(toInteger(round(r.value_brl * 100))), 0) AS total_centavos,
               coalesce(sum(toInteger(round(r.finalidade_definida_brl * 100))), 0) AS finalidade_definida_centavos,
               coalesce(sum(toInteger(round(r.transferencia_especial_brl * 100))), 0) AS transferencia_especial_centavos,
               coalesce(sum(toInteger(round(r.bancada_brl * 100))), 0) AS bancada_centavos,
               coalesce(sum(toInteger(round(r.comissao_brl * 100))), 0) AS comissao_centavos,
               coalesce(sum(toInteger(round(r.relator_brl * 100))), 0) AS relator_centavos
        """,
        is_sentinel=is_sentinel,
    ).single()

    if int(am_rec["rel_count"]) != projection.amendment_edge_count:
        raise ReconciliationError(
            f"Neo4j SENT_AMENDMENT count {am_rec['rel_count']} != projected {projection.amendment_edge_count}"
        )
    if int(am_rec["payment_count"]) != projection.amendment_payment_count:
        raise ReconciliationError(
            f"Neo4j SENT_AMENDMENT edge_count sum {am_rec['payment_count']} "
            f"!= projected {projection.amendment_payment_count}"
        )
    expected_am_centavos = _centavos(projection.amendment_brl)
    if int(am_rec["total_centavos"]) != expected_am_centavos:
        raise ReconciliationError(
            f"Neo4j SENT_AMENDMENT centavos {am_rec['total_centavos']} != projected {expected_am_centavos}"
        )
    proj_by_type = projection.amendment_by_type
    for t in AMENDMENT_TYPES:
        got_c = int(am_rec[f"{t}_centavos"])
        exp_c = _centavos(proj_by_type.get(t, Decimal("0.00")))
        if got_c != exp_c:
            raise ReconciliationError(
                f"Neo4j SENT_AMENDMENT {t} centavos {got_c} != projected {exp_c}"
            )

    q_rec = tx.run(
        """
        MATCH (p:Person)-[r:PAID_VIA_QUOTA]->(s:Supplier)
        WHERE (coalesce(s.name, '') STARTS WITH 'ZZTEST') = $is_sentinel
        RETURN count(r) AS rel_count,
               coalesce(sum(r.expense_count), 0) AS expense_count,
               coalesce(sum(toInteger(round(r.value_brl * 100))), 0) AS total_centavos,
               coalesce(sum(toInteger(round(r.camara_brl * 100))), 0) AS camara_centavos,
               coalesce(sum(toInteger(round(r.senado_brl * 100))), 0) AS senado_centavos
        """,
        is_sentinel=is_sentinel,
    ).single()

    if int(q_rec["rel_count"]) != projection.quota_edge_count:
        raise ReconciliationError(
            f"Neo4j PAID_VIA_QUOTA count {q_rec['rel_count']} != projected {projection.quota_edge_count}"
        )
    if int(q_rec["expense_count"]) != projection.quota_expense_count:
        raise ReconciliationError(
            f"Neo4j PAID_VIA_QUOTA expense_count sum {q_rec['expense_count']} "
            f"!= projected {projection.quota_expense_count}"
        )
    expected_q_centavos = _centavos(projection.quota_brl)
    if int(q_rec["total_centavos"]) != expected_q_centavos:
        raise ReconciliationError(
            f"Neo4j PAID_VIA_QUOTA centavos {q_rec['total_centavos']} != projected {expected_q_centavos}"
        )
    proj_by_house = projection.quota_by_house
    for h in QUOTA_HOUSES:
        got_c = int(q_rec[f"{h}_centavos"])
        exp_c = _centavos(proj_by_house.get(h, Decimal("0.00")))
        if got_c != exp_c:
            raise ReconciliationError(
                f"Neo4j PAID_VIA_QUOTA {h} centavos {got_c} != projected {exp_c}"
            )

    return {
        "persisted_nodes": sum(actual_nodes),
        "persisted_rels": int(am_rec["rel_count"]) + int(q_rec["rel_count"]),
        "persisted_centavos": int(am_rec["total_centavos"]) + int(q_rec["total_centavos"]),
    }


def rebuild_v2_graph(
    engine: Engine,
    driver: Driver | None = None,
    *,
    profile: DataProfile | str | None = None,
    scope: GraphScope = UNSCOPED,
    partition_key: str | None = None,
    budget: int | None = None,
    before_commit: Callable[[Any], None] | None = None,
    raise_on_budget_exceeded: bool = True,
    raise_on_stale_read_model: bool = True,
    raise_on_error: bool = False,
) -> PartitionResult:
    """Execute the 6-step v2 graph rebuild algorithm."""
    resolved_profile = profile if isinstance(profile, DataProfile) else get_profile(profile)
    key = partition_key or scope.partition_key
    owns_driver = driver is None
    active_driver = driver or make_neo4j_driver()
    projection: GraphProjection | None = None
    stats: dict[str, Any] = {}
    budget_err: GraphBudgetExceededError | None = None
    stale_err: ReadModelStaleError | None = None

    try:
        with advisory_lock(engine, LOCK_NAME):
            try:
                # Step 1 & Step 2: REPEATABLE READ staging + exact preflight projection
                with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
                    with conn.begin():
                        try:
                            check_read_model_freshness(conn, scope=scope)
                        except ReadModelStaleError as err:
                            stale_err = err
                            raise
                        projection = project_v2_graph(conn, resolved_profile, scope=scope)

                stats = projection.stats(budget=budget)
                log.info("v2_graph preflight: %s", json.dumps(stats, sort_keys=True))

                # Step 3: Refuse before touching Neo4j when over budget
                if projection.exceeds_budget(budget=budget):
                    eff_budget = projection.effective_budget(budget)
                    msg = (
                        f"profile {resolved_profile.name!r} projected {projection.node_count} nodes + "
                        f"{projection.relationship_count} relationships = {projection.combined_count} "
                        f"(budget {eff_budget}); refusing before Neo4j write"
                    )
                    budget_err = GraphBudgetExceededError(msg, projection=projection)
                    raise budget_err

                # Step 4 & Step 5: Ensure constraints, rebuild v2 namespace & reconcile in one tx
                with active_driver.session() as session:
                    ensure_v2_constraints(session)
                    with session.begin_transaction() as tx:
                        _write_projection_tx(tx, projection, scope=scope)
                        if before_commit is not None:
                            before_commit(tx)
                        rec = reconcile_v2_graph(tx, projection, scope=scope)
                        tx.commit()

                persisted_rows = rec["persisted_nodes"] + rec["persisted_rels"]
                persisted_sum = (Decimal(rec["persisted_centavos"]) / Decimal(100)).quantize(
                    Decimal("0.01")
                )
                source_rows = projection.combined_count
                result = PartitionResult(
                    SOURCE,
                    key,
                    "ok",
                    source_rows,
                    persisted_rows,
                    projection.total_brl,
                    persisted_sum,
                    stats,
                )
            except LoadInProgressError:
                raise
            except ReadModelStaleError as exc:
                stale_err = exc
                log.warning("v2_graph rebuild refused: read model is stale; prior graph preserved")
                source_rows = projection.combined_count if projection is not None else 0
                source_sum = projection.total_brl if projection is not None else None
                result = PartitionResult(
                    SOURCE,
                    key,
                    "error",
                    source_rows,
                    0,
                    source_sum,
                    None,
                    stats,
                    f"ReadModelStaleError: {exc}"[:2000],
                )
                if stale_err is not None:
                    stale_err.result = result
            except Exception as exc:  # noqa: BLE001 - logged in dataset_partition, prior graph kept
                log.exception("v2_graph rebuild failed; prior graph preserved")
                source_rows = projection.combined_count if projection is not None else 0
                source_sum = projection.total_brl if projection is not None else None
                result = PartitionResult(
                    SOURCE,
                    key,
                    "error",
                    source_rows,
                    0,
                    source_sum,
                    None,
                    stats,
                    f"{type(exc).__name__}: {exc}"[:2000],
                )
                if budget_err is not None:
                    budget_err.result = result
                elif raise_on_error:
                    log_partition(engine, result, profile=resolved_profile.name)
                    raise
        # Step 6: Publish run in dataset_partition
        log_partition(engine, result, profile=resolved_profile.name)
        if budget_err is not None and raise_on_budget_exceeded:
            raise budget_err
        if stale_err is not None and raise_on_stale_read_model:
            raise stale_err
        return result
    finally:
        if owns_driver:
            active_driver.close()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(
        description="Build or inspect the Neo4j v2 graph projection (P3-2, ADR-020/022)."
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="data profile (default: DATA_PROFILE or profiles.yaml default)",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="compute and print node/relationship counts across profiles without touching Neo4j",
    )
    parser.add_argument(
        "--profiles",
        nargs="+",
        default=list(REPORT_PROFILES),
        help="profiles to include in --report (default: full pix free_tier)",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="output format for --report (default: markdown)",
    )
    args = parser.parse_args(argv)
    engine = make_engine()
    try:
        if args.report:
            projections = project_all_profiles(engine, args.profiles)
            print(format_projection_report(projections, fmt=args.format))
            return 0
        try:
            result = rebuild_v2_graph(engine, profile=args.profile)
        except (GraphBudgetExceededError, ReadModelStaleError) as exc:
            log.error("v2_graph refused: %s", exc)
            return 2
        log.info(
            "%s %s %s: entities %d/%d, sum %s/%s, stats=%s, error=%s",
            result.source,
            result.partition_key,
            result.status,
            result.persisted_rows,
            result.source_rows,
            result.persisted_sum,
            result.source_sum,
            result.stats,
            result.error,
        )
        return 0 if result.ok else 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
