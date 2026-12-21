"""retire_legacy_graph.py -- remove the legacy Neo4j graph (P3-7 legacy retirement, ADR-022 §6 / CC-4).

The legacy deputy-centric graph -- `:Deputy` nodes, `:Beneficiary` nodes keyed by `cnpj_cpf` that are
NOT v2 `:Supplier` nodes, the `:Party` / `:State` / `:Municipality` scaffolding older stacks may still
hold, every relationship touching them (legacy per-code `[:SENT_AMENDMENT]`, `[:PAID_VIA_CEAP]`,
`[:MEMBER_OF]`, ...) and their constraints/indexes (`deputy_camara_id`, `beneficiary_cnpj`, ...) -- is
frozen since P3-6 and read by nothing since P3-7. This command deletes it and leaves the v2 projection
(`:Person`, `:CollectiveAuthor`, `:Beneficiary:Supplier`, `[:SENT_AMENDMENT]` / `[:PAID_VIA_QUOTA]`
pair aggregates, the `v2_*` constraints) untouched; it verifies that the v2 counts did not move.

Safety (never run by the v2 refresh chain):
- dry run by default: prints what it would delete; `--apply` deletes;
- refuses while the legacy PostgreSQL tables still exist, i.e. before migration 014 ran with its
  fresh-backup guard (the legacy graph is a projection of those tables, so the backup of the tables
  is the backup of the graph). `LEGACY_DROP_SKIP_BACKUP_CHECK=1` overrides (throw-away stacks only);
- refuses on a database that looks like the owner's live app (PostgreSQL database named `cotagraph`
  holding real data -- the same rule as `backend/app/legacy_retirement.py`, which the backend owns;
  backend and ingestion share no code) unless `LEGACY_DROP_ALLOW_LIVE=1`.

Deletes in batches of 1,000 (`CALL { ... } IN TRANSACTIONS`) so it fits a 1 GiB heap's transaction pool.

Run:  python -m pipelines.retire_legacy_graph            # plan only
      python -m pipelines.retire_legacy_graph --apply    # make retire-legacy-graph
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field

from neo4j import GraphDatabase
from sqlalchemy import text

from pipelines.v2_schema import make_engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("retire_legacy_graph")
# Counting labels an old stack never had (:Party, :State, ...) is expected; skip the server's warnings.
logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)

LEGACY_PG_TABLES = ("company_totals", "amendments", "ceap_expenses", "deputies", "beneficiaries", "sync_logs")
LIVE_DATABASE_NAME = "cotagraph"
ENV_SKIP_BACKUP = "LEGACY_DROP_SKIP_BACKUP_CHECK"
ENV_ALLOW_LIVE = "LEGACY_DROP_ALLOW_LIVE"

SCAFFOLDING_LABELS = ("Party", "State", "Municipality")
# A legacy node: any :Deputy or scaffolding node, or a :Beneficiary that is not a v2 :Supplier.
LEGACY_NODE = "(n:Deputy OR n:Party OR n:State OR n:Municipality OR (n:Beneficiary AND NOT n:Supplier))"
V2_NODE = "(n:Person OR n:CollectiveAuthor OR n:Supplier)"
LEGACY_LABELS = {"Deputy", *SCAFFOLDING_LABELS}
BATCH = 1000


class RetirementRefused(RuntimeError):
    """A guard refused the cleanup; nothing was deleted."""


@dataclass
class GraphPlan:
    legacy_nodes: dict[str, int] = field(default_factory=dict)
    legacy_rels: dict[str, int] = field(default_factory=dict)
    schema: list[str] = field(default_factory=list)  # constraint / index names
    v2_nodes: int = 0
    v2_rels: int = 0

    @property
    def empty(self) -> bool:
        return not any(self.legacy_nodes.values()) and not any(self.legacy_rels.values()) and not self.schema

    def describe(self) -> str:
        lines = ["legacy graph retirement will DELETE:"]
        lines += [f"  nodes {label:<28} {n:>9}" for label, n in self.legacy_nodes.items()]
        lines += [f"  rels  {rel:<28} {n:>9}" for rel, n in self.legacy_rels.items()]
        lines += [f"  schema {name}" for name in self.schema]
        lines.append(f"and KEEP the v2 projection: {self.v2_nodes} nodes, {self.v2_rels} relationships")
        return "\n".join(lines)


def _single(session, query: str, **params) -> int:
    return session.run(query, **params).single()[0]


def legacy_schema(session) -> list[str]:
    """Constraint and index names on legacy labels (or on :Beneficiary(cnpj_cpf)); never a v2_* one."""
    names = []
    for kind in ("CONSTRAINTS", "INDEXES"):
        for rec in session.run(f"SHOW {kind} YIELD name, labelsOrTypes, properties RETURN name, labelsOrTypes, properties"):
            labels = set(rec["labelsOrTypes"] or [])
            props = set(rec["properties"] or [])
            legacy = bool(labels & LEGACY_LABELS) or ("Beneficiary" in labels and "cnpj_cpf" in props)
            if legacy and not rec["name"].startswith("v2_") and rec["name"] not in names:
                names.append(rec["name"])
    return names


def _scope(var: str, name_prefix: str | None) -> str:
    """Extra predicate restricting a node to the test scope (names starting with `name_prefix`)."""
    if name_prefix is None:
        return ""
    return f" AND coalesce({var}.name, {var}.acronym, {var}.uf, '') STARTS WITH $prefix"


def plan(session, name_prefix: str | None = None) -> GraphPlan:
    """What the cleanup would delete (and the v2 counts it must keep). `name_prefix` scopes it to test
    sentinels; the real cleanup passes None."""
    p, prm = GraphPlan(), {"prefix": name_prefix}
    for label in ("Deputy", *SCAFFOLDING_LABELS):
        p.legacy_nodes[f":{label}"] = _single(
            session, f"MATCH (n:{label}) WHERE true{_scope('n', name_prefix)} RETURN count(n)", **prm)
    p.legacy_nodes[":Beneficiary (not :Supplier)"] = _single(
        session, f"MATCH (n:Beneficiary) WHERE NOT n:Supplier{_scope('n', name_prefix)} RETURN count(n)", **prm)
    for rec in session.run(f"MATCH (n)-[r]-() WHERE {LEGACY_NODE}{_scope('n', name_prefix)} "
                           "RETURN type(r) AS t, count(DISTINCT r) AS c ORDER BY t", **prm):
        p.legacy_rels[f"[:{rec['t']}]"] = rec["c"]
    p.schema = legacy_schema(session) if name_prefix is None else []
    p.v2_nodes = _single(session, f"MATCH (n) WHERE {V2_NODE} RETURN count(n)")
    p.v2_rels = _single(session, "MATCH (n)-[r]->(m) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) "
                                 "AND (m:Person OR m:CollectiveAuthor OR m:Supplier) RETURN count(r)")
    return p


def guard(pg_conn, env: Mapping[str, str], live_database: str = LIVE_DATABASE_NAME) -> list[str]:
    """Refusals ([] = allowed): legacy tables still present (migration 014 not run) and live-looking target."""
    refusals, notes = [], []
    present = [t for t in LEGACY_PG_TABLES
               if pg_conn.execute(text("SELECT to_regclass(:n)"), {"n": f"public.{t}"}).scalar() is not None]
    if present and env.get(ENV_SKIP_BACKUP, "").strip() != "1":
        refusals.append(f"the legacy PostgreSQL relations still exist ({', '.join(present)}): run the guarded "
                        f"drop first (make retire-legacy), which needs a fresh backup; {ENV_SKIP_BACKUP}=1 overrides")
    database = pg_conn.execute(text("SELECT current_database()")).scalar_one()
    if database == live_database:
        real = pg_conn.execute(text(
            "SELECT count(*) FROM person WHERE civil_name_norm NOT LIKE 'ZZTEST%'")).scalar_one()
        if real and env.get(ENV_ALLOW_LIVE, "").strip() != "1":
            refusals.append(f"this looks like the owner's live database: '{database}' (the app's default name) "
                            f"holds {real} real people. Set {ENV_ALLOW_LIVE}=1 only for the decided live retirement")
        elif real:
            notes.append(f"{ENV_ALLOW_LIVE}=1: proceeding on a live-looking database '{database}'")
    for note in notes:
        log.warning(note)
    return refusals


def apply(session, name_prefix: str | None = None) -> None:
    """Delete the legacy graph in batches (auto-commit transactions), then its constraints/indexes
    (not in the sentinel-scoped test mode)."""
    session.run(f"MATCH (n) WHERE {LEGACY_NODE}{_scope('n', name_prefix)} "
                f"CALL {{ WITH n DETACH DELETE n }} IN TRANSACTIONS OF {BATCH} ROWS", prefix=name_prefix).consume()
    if name_prefix is not None:
        return
    constraints = {r["name"] for r in session.run("SHOW CONSTRAINTS YIELD name")}
    for name in legacy_schema(session):  # dropping a constraint also drops its backing index
        kind = "CONSTRAINT" if name in constraints else "INDEX"
        session.run(f"DROP {kind} `{name}` IF EXISTS").consume()


def retire_legacy_graph(engine, driver, *, do_apply: bool, env: Mapping[str, str] | None = None,
                        live_database: str = LIVE_DATABASE_NAME, name_prefix: str | None = None) -> GraphPlan:
    """Plan (and with `do_apply`, run) the cleanup; returns the plan after the run. Raises on refusal or
    if the v2 projection changed. `name_prefix` limits it to test sentinels (tests only)."""
    env = os.environ if env is None else env
    with engine.connect() as pg_conn:
        db = pg_conn.execute(text("SELECT current_database()")).scalar_one()
        log.info("target: PostgreSQL database %s, Neo4j %s", db, os.environ.get("NEO4J_URI", "bolt://neo4j:7687"))
        refusals = guard(pg_conn, env, live_database)
    with driver.session() as session:
        before = plan(session, name_prefix)
        log.info("%s", before.describe())
        if refusals:
            raise RetirementRefused("REFUSED -- nothing was deleted:\n" + "\n".join(f"  - {r}" for r in refusals))
        if not do_apply:
            log.info("plan only (pass --apply to delete)")
            return before
        if before.empty:
            log.info("no legacy graph left: nothing to delete")
            return before
        apply(session, name_prefix)
        after = plan(session, name_prefix)
    if not after.empty:
        raise RuntimeError(f"legacy graph still present after the cleanup:\n{after.describe()}")
    if (after.v2_nodes, after.v2_rels) != (before.v2_nodes, before.v2_rels):
        raise RuntimeError(f"the v2 projection changed: {before.v2_nodes}/{before.v2_rels} -> "
                           f"{after.v2_nodes}/{after.v2_rels}")
    log.info("legacy graph removed; v2 projection unchanged (%d nodes, %d relationships)", after.v2_nodes, after.v2_rels)
    return after


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="delete (default: print the plan only)")
    args = parser.parse_args(argv)
    engine = make_engine()
    driver = GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://neo4j:7687"),
        auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "localdev_only")),
    )
    try:
        retire_legacy_graph(engine, driver, do_apply=args.apply)
    except RetirementRefused as refused:
        log.error("%s", refused)
        return 2
    finally:
        driver.close()
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
