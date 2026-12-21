"""Refresh the data-foundation-v2 read model (P3-1, ADR-022) after a v2 load.

One REPEATABLE READ transaction, so every step sees the same facts:
1. prune fact-orphaned suppliers (supplier_dim) and authors (siop_authors) - left by partition
   replaces and profile switches; idempotent;
2. REFRESH MATERIALIZED VIEW CONCURRENTLY supplier_totals, person_current_mandate (migration 012),
   person_totals (migration 013) and then the nine indicator views (migrations 016, 019 and 022, ADR-024:
   they read supplier_totals, person_current_mandate and, for `inicio_recente` and `dirigente_comum`, the
   Receita Federal registry supplier_registry / supplier_partner); readers are never blocked;
3. reconcile supplier_totals with the facts: supplier count and signed BRL sum of
   amendment_payment + quota_expense must equal the aggregate (ADR-019), and person_totals with
   the facts of person authors and mandates (persons, BRL, rows), else roll back;
4. gates: no aggregate name may still carry a glued 12+ digit number (CNPJ/code) unless the name is
   the supplier's own CNPJ (the source gave no name), and no indicator row may name an ineligible
   supplier (individual aggregate, unidentified, payment intermediary), else roll back.
Every attempt is logged in dataset_partition (source 'v2_read_model'). The run holds the session
advisory lock 'v2_read_model' and fails fast if another refresh runs. A fact load committing a
reference to a supplier the prune deletes makes one of them fail on the foreign key (never a
silent loss); rerun it.
Every v2 loader's main() calls refresh_read_model() after a successful load; `make read-model-v2`
runs it alone. Run: python -m pipelines.v2_read_model
"""
from __future__ import annotations

import logging
import sys
import time
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Engine

from pipelines.partition_load import (
    LoadInProgressError, PartitionResult, ReconciliationError, advisory_lock, log_partition,
)
from pipelines.siop_authors import prune_orphan_authors
from pipelines.supplier_dim import prune_orphan_suppliers
from pipelines.v2_schema import make_engine

log = logging.getLogger("v2_read_model")
SOURCE = "v2_read_model"
LOCK_NAME = "v2_read_model"
DEFAULT_PARTITION_KEY = "supplier_totals"
AMENDMENT_SOURCE = "cgu_amendments"
VIEWS = ("supplier_totals", "person_current_mandate", "person_totals")
# Migrations 016, 019 and 022 / ADR-024. Refreshed after VIEWS (they read supplier_totals and
# person_current_mandate; `inicio_recente` also reads supplier_registry and `dirigente_comum` supplier_registry and
# supplier_partner, which are loaded outside the read model by `make rfb`).
INDICATOR_CODES = (
    "sobreposicao", "autor_unico", "concentracao_autor", "concentracao_coletiva", "cota_compartilhada",
    "fora_da_uf", "recorrencia", "inicio_recente", "dirigente_comum",
)
INDICATOR_VIEWS = tuple(f"indicator_{code}" for code in INDICATOR_CODES)
GLUED_DIGITS = "[0-9]{12,}"


class ReadModelGateError(Exception):
    """The read model would publish a supplier name with a glued CNPJ/code, or an indicator row naming
    an ineligible supplier; rolled back."""


def amendment_profile(conn) -> str:
    """Profile of the live amendment partitions (newest ok load per year): one name, 'mixed', or
    'full' when no amendment partition is loaded (the profiles.yaml default)."""
    profiles = conn.execute(text("""
        SELECT DISTINCT profile FROM (
            SELECT DISTINCT ON (partition_key) profile FROM dataset_partition
            WHERE source = :s AND status = 'ok' ORDER BY partition_key, loaded_at DESC, id DESC
        ) live
    """), {"s": AMENDMENT_SOURCE}).scalars().all()
    if not profiles:
        return "full"
    return profiles[0] if len(profiles) == 1 else "mixed"


def _facts(conn) -> tuple[int, Decimal, Decimal, Decimal, Decimal, int, int]:
    row = conn.execute(text("""
        SELECT (SELECT count(*) FROM (SELECT beneficiary_supplier_id FROM amendment_payment
                                      UNION SELECT supplier_id FROM quota_expense) s),
               (SELECT coalesce(sum(value_brl), 0) FROM amendment_payment)
             + (SELECT coalesce(sum(net_brl), 0) FROM quota_expense),
               (SELECT coalesce(sum(value_brl), 0) FROM amendment_payment),
               (SELECT coalesce(sum(net_brl), 0) FROM quota_expense),
               (SELECT coalesce(sum(net_brl) FILTER (WHERE house = 'camara'), 0)
                     + coalesce(sum(net_brl) FILTER (WHERE house = 'senado'), 0) FROM quota_expense),
               (SELECT count(*) FROM amendment_payment),
               (SELECT count(*) FROM quota_expense)
    """)).one()
    return tuple(row)


def _aggregate(conn) -> tuple[int, Decimal, Decimal, Decimal, Decimal, int, int]:
    row = conn.execute(text("""
        SELECT count(*),
               coalesce(sum(total_brl), 0),
               coalesce(sum(amendment_brl), 0),
               coalesce(sum(quota_brl), 0),
               coalesce(sum(quota_camara_brl + quota_senado_brl), 0),
               coalesce(sum(amendment_payment_count), 0)::bigint,
               coalesce(sum(quota_expense_count), 0)::bigint
        FROM supplier_totals
    """)).one()
    return tuple(row)


def _person_facts(conn) -> tuple[int, Decimal, int, Decimal, int]:
    """(persons, signed BRL and payments of person authors, net BRL and rows of mandate quota)."""
    return tuple(conn.execute(text("""
        SELECT (SELECT count(*) FROM person),
               (SELECT coalesce(sum(ap.value_brl), 0) FROM amendment_payment ap
                JOIN amendment a ON a.id = ap.amendment_id JOIN author au ON au.id = a.author_id
                WHERE au.person_id IS NOT NULL),
               (SELECT count(*) FROM amendment_payment ap
                JOIN amendment a ON a.id = ap.amendment_id JOIN author au ON au.id = a.author_id
                WHERE au.person_id IS NOT NULL),
               (SELECT coalesce(sum(net_brl), 0) FROM quota_expense WHERE mandate_id IS NOT NULL),
               (SELECT count(*) FROM quota_expense WHERE mandate_id IS NOT NULL)
    """)).one())


def _person_aggregate(conn) -> tuple[int, Decimal, int, Decimal, int]:
    return tuple(conn.execute(text("""
        SELECT count(*), coalesce(sum(amendment_brl), 0), coalesce(sum(amendment_payment_count), 0)::bigint,
               coalesce(sum(quota_brl), 0), coalesce(sum(quota_expense_count), 0)::bigint
        FROM person_totals
    """)).one())


def _indicator_ineligible_rows(conn) -> int:
    """Indicator rows whose supplier may not be named: an individual aggregate, an unidentified beneficiary
    or the payment intermediary (ADR-022 CC-2, ADR-024 section 2). The views exclude them; this is the gate."""
    return sum(conn.execute(text(
        f"SELECT count(*) FROM {view} i JOIN supplier s ON s.id = i.supplier_id "
        "WHERE NOT supplier_graph_eligible(s.kind, s.cnpj)"
    )).scalar_one() for view in INDICATOR_VIEWS)


def refresh_read_model(engine: Engine, *, partition_key: str = DEFAULT_PARTITION_KEY,
                       supplier_key_pattern: str | None = None,
                       author_code_pattern: str | None = None) -> PartitionResult:
    """Steps 1-4 of the module docstring. The patterns scope the prunes (tests: sentinel rows only)."""
    stats: dict[str, int] = {}
    source_rows, source_sum, persisted_rows, persisted_sum = 0, None, 0, None
    profile = "full"
    with advisory_lock(engine, LOCK_NAME):
        try:
            with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
                with conn.begin():
                    profile = amendment_profile(conn)
                    stats["pruned_suppliers"] = prune_orphan_suppliers(conn, key_pattern=supplier_key_pattern)
                    stats["pruned_authors"] = prune_orphan_authors(conn, code_pattern=author_code_pattern)
                    for view in VIEWS:
                        conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))
                    started = time.monotonic()
                    for view in INDICATOR_VIEWS:
                        conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))
                    stats["indicator_refresh_ms"] = round((time.monotonic() - started) * 1000)
                    facts = _facts(conn)
                    agg = _aggregate(conn)
                    source_rows, source_sum = facts[0], facts[1]
                    persisted_rows, persisted_sum = agg[0], agg[1]
                    if facts != agg:
                        raise ReconciliationError(
                            f"supplier_totals {agg} != facts {facts}")
                    person_facts, person_agg = _person_facts(conn), _person_aggregate(conn)
                    if person_facts != person_agg:
                        raise ReconciliationError(
                            f"person_totals {person_agg} != facts {person_facts}")
                    stats["glued_digit_names"] = conn.execute(text(
                        "SELECT count(*) FROM supplier WHERE kind IN ('company', 'public_entity', 'airline_no_cnpj') "
                        "AND canonical_name ~ :g AND canonical_name IS DISTINCT FROM cnpj"
                    ), {"g": GLUED_DIGITS}).scalar_one()
                    leaked = conn.execute(text(
                        "SELECT count(*) FROM supplier_totals WHERE name ~ :g AND name IS DISTINCT FROM cnpj"
                    ), {"g": GLUED_DIGITS}).scalar_one()
                    if leaked:
                        raise ReadModelGateError(f"{leaked} supplier_totals names still carry a glued number")
                    ineligible = _indicator_ineligible_rows(conn)
                    if ineligible:
                        raise ReadModelGateError(f"{ineligible} indicator rows name an ineligible supplier")
                    for code, view in zip(INDICATOR_CODES, INDICATOR_VIEWS):
                        stats[f"indicator_rows_{code}"] = conn.execute(text(f"SELECT count(*) FROM {view}")).scalar_one()
                    stats["graph_eligible_suppliers"] = conn.execute(text(
                        "SELECT count(*) FROM supplier_totals WHERE graph_eligible")).scalar_one()
                    stats["person_current_mandates"] = conn.execute(text(
                        "SELECT count(*) FROM person_current_mandate")).scalar_one()
            result = PartitionResult(SOURCE, partition_key, "ok", source_rows, persisted_rows,
                                     source_sum, persisted_sum, stats)
        except LoadInProgressError:
            raise
        except Exception as exc:  # noqa: BLE001 - logged as an 'error' run, previous read model kept
            log.exception("read model refresh failed")
            result = PartitionResult(SOURCE, partition_key, "error", source_rows, 0, source_sum, None, stats,
                                     f"{type(exc).__name__}: {exc}"[:2000])
    log_partition(engine, result, profile=profile)
    return result


def log_result(result: PartitionResult) -> None:
    log.info("%s %s %s: suppliers %d/%d, sum %s/%s, stats=%s, error=%s", result.source, result.partition_key,
             result.status, result.persisted_rows, result.source_rows, result.persisted_sum, result.source_sum,
             result.stats, result.error)


def refresh_after_load(engine: Engine) -> bool:
    """Called at the end of every v2 loader run: refresh + log; False when it failed or another
    refresh holds the lock (rerun `make read-model-v2`)."""
    try:
        result = refresh_read_model(engine)
    except LoadInProgressError as exc:
        log.error("read model not refreshed (%s); rerun `make read-model-v2`", exc)
        return False
    log_result(result)
    return result.ok


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    engine = make_engine()
    try:
        result = refresh_read_model(engine)
        log_result(result)
    finally:
        engine.dispose()
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
