"""retire_legacy_graph (P3-7): deletes the legacy deputy graph, keeps the v2 projection, refuses before the
guarded PostgreSQL drop and on a live-looking database. Real PostgreSQL + Neo4j, no mocks.

The cleanup itself is a global mutator; every test here runs it in the sentinel-scoped mode
(`name_prefix='ZZTEST'`, no schema drop) so real nodes -- legacy or v2 -- are never touched, which the
`graph` fixture asserts."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text

from pipelines.retire_legacy_graph import (
    ENV_ALLOW_LIVE,
    ENV_SKIP_BACKUP,
    RetirementRefused,
    guard,
    plan,
    retire_legacy_graph,
)
from pipelines.v2_graph_loader import make_neo4j_driver

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://cotagraph:localdev_only@postgres:5432/cotagraph")
PREFIX = "ZZTEST"
NOT_LIVE = "a_database_name_no_stack_uses"


def _cleanup(session) -> None:
    session.run("MATCH (n) WHERE n.name STARTS WITH 'ZZTEST RETIRE' DETACH DELETE n").consume()


def _real_counts(session) -> tuple[int, int]:
    nodes = session.run("MATCH (n) WHERE NOT coalesce(n.name, '') STARTS WITH 'ZZTEST' RETURN count(n)").single()[0]
    rels = session.run("MATCH (n)-[r]-(m) WHERE NOT coalesce(n.name, '') STARTS WITH 'ZZTEST' "
                       "AND NOT coalesce(m.name, '') STARTS WITH 'ZZTEST' RETURN count(DISTINCT r)").single()[0]
    return nodes, rels


@pytest.fixture
def engine():
    e = create_engine(DATABASE_URL)
    yield e
    e.dispose()


@pytest.fixture
def graph():
    """Sentinel legacy graph (deputy, legacy beneficiary, scaffolding party) next to a sentinel v2
    supplier the legacy deputy also paid (shared relationship type); real data guarded."""
    driver = make_neo4j_driver()
    with driver.session() as s:
        _cleanup(s)
        before = _real_counts(s)
        s.run("""
            CREATE (d:Deputy {camara_id: 9990701, name: 'ZZTEST RETIRE DEPUTY'})
            CREATE (b:Beneficiary {cnpj_cpf: '99907010000101', name: 'ZZTEST RETIRE LEGACY BENEFICIARY'})
            CREATE (p:Party {acronym: 'ZZTEST', name: 'ZZTEST RETIRE PARTY'})
            CREATE (v:Beneficiary:Supplier {supplier_id: 2147480001, name: 'ZZTEST RETIRE V2 SUPPLIER'})
            CREATE (a:Person {person_id: 2147480002, name: 'ZZTEST RETIRE V2 PERSON'})
            CREATE (d)-[:SENT_AMENDMENT {amendment_code: 'ZZ-1'}]->(b)
            CREATE (d)-[:PAID_VIA_CEAP]->(b)
            CREATE (d)-[:MEMBER_OF]->(p)
            CREATE (d)-[:SENT_AMENDMENT {amendment_code: 'ZZ-2'}]->(v)
            CREATE (a)-[:PAID_VIA_QUOTA {value_brl: 1.0}]->(v)
        """).consume()
    try:
        yield driver
    finally:
        with driver.session() as s:
            _cleanup(s)
            after = _real_counts(s)
        driver.close()
        assert after == before, f"REAL NEO4J DATA MUTATED by retire_legacy_graph tests: {before} -> {after}"


def test_plan_lists_the_legacy_graph_and_the_v2_counts_it_keeps(graph):
    with graph.session() as s:
        p = plan(s, PREFIX)
    assert p.legacy_nodes == {":Deputy": 1, ":Party": 1, ":State": 0, ":Municipality": 0,
                              ":Beneficiary (not :Supplier)": 1}
    assert p.legacy_rels == {"[:MEMBER_OF]": 1, "[:PAID_VIA_CEAP]": 1, "[:SENT_AMENDMENT]": 2}
    assert p.schema == []  # scoped mode never touches constraints / indexes
    assert "will DELETE" in p.describe()


def test_dry_run_deletes_nothing(engine, graph):
    retire_legacy_graph(engine, graph, do_apply=False, env={ENV_SKIP_BACKUP: "1"}, live_database=NOT_LIVE,
                        name_prefix=PREFIX)
    with graph.session() as s:
        assert plan(s, PREFIX).legacy_nodes[":Deputy"] == 1


def test_apply_removes_the_legacy_graph_and_keeps_v2(engine, graph):
    after = retire_legacy_graph(engine, graph, do_apply=True, env={ENV_SKIP_BACKUP: "1"},
                                live_database=NOT_LIVE, name_prefix=PREFIX)
    assert after.empty
    with graph.session() as s:
        kept = s.run("MATCH (a:Person {person_id: 2147480002})-[r:PAID_VIA_QUOTA]->"
                     "(v:Beneficiary:Supplier {supplier_id: 2147480001}) RETURN count(r)").single()[0]
        dangling = s.run("MATCH (v:Supplier {supplier_id: 2147480001})<-[r:SENT_AMENDMENT]-() RETURN count(r)").single()[0]
    assert (kept, dangling) == (1, 0)  # the v2 pair survives; the legacy edge into the v2 node went


def test_refuses_while_the_legacy_tables_exist(engine):
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            conn.execute(text("CREATE TABLE IF NOT EXISTS sync_logs (id serial PRIMARY KEY)"))
            refusals = guard(conn, {}, NOT_LIVE)
            assert any("legacy PostgreSQL relations still exist" in r for r in refusals)
            assert guard(conn, {ENV_SKIP_BACKUP: "1"}, NOT_LIVE) == []
        finally:
            tx.rollback()


def test_refuses_on_a_live_looking_database(engine):
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            this_db = conn.execute(text("SELECT current_database()")).scalar_one()
            conn.execute(text("INSERT INTO person (civil_name, civil_name_norm, display_name) "
                              "VALUES ('Real Looking', 'REAL LOOKING PERSON', 'Real Looking')"))
            assert any("owner's live database" in r for r in guard(conn, {}, this_db))
            assert guard(conn, {ENV_ALLOW_LIVE: "1"}, this_db) == []
        finally:
            tx.rollback()


def test_refusal_raises_before_any_delete(engine, graph):
    with engine.connect() as conn:
        this_db = conn.execute(text("SELECT current_database()")).scalar_one()
    with engine.connect() as conn:
        real = conn.execute(text("SELECT count(*) FROM person WHERE civil_name_norm NOT LIKE 'ZZTEST%'")).scalar_one()
    if real == 0:
        pytest.skip("needs real people in the database to look live")
    with pytest.raises(RetirementRefused):
        retire_legacy_graph(engine, graph, do_apply=True, env={}, live_database=this_db, name_prefix=PREFIX)
    with graph.session() as s:
        assert plan(s, PREFIX).legacy_nodes[":Deputy"] == 1
