"""Real-DB sentinel tests for ingestion/pipelines/v2_graph_loader.py (P3-2, ADR-020/021/022).

Tests run against real PostgreSQL and real Neo4j with zero mocks:
1. Exact projection across full, pix, and free_tier profiles + report formatter
2. Refusal before Neo4j mutation when projected nodes + relationships exceed budget
3. Idempotent rebuild
4. Stale node and edge removal on profile switch or fact deletion
5. Aggregate correctness (Person, CollectiveAuthor, Beneficiary:Supplier, SENT_AMENDMENT, PAID_VIA_QUOTA)
6. CC-2 exclusions (Banco do Brasil 00000000000191, individual_aggregate, unidentified, unresolved person)
7. Graph totals equal Postgres relational truth
8. Prior v2 graph preserved on reconciliation or mid-tx failure, and nodes outside the v2 namespace
   (a foreign canary) never touched
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
import hashlib
from typing import Any

import pytest
from sqlalchemy import text

from pipelines.partition_load import LoadInProgressError, ReconciliationError, advisory_lock
from pipelines.profiles import get_profile
from pipelines.v2_graph_loader import (
    BANCO_DO_BRASIL_CNPJ,
    GraphBudgetExceededError,
    LOCK_NAME,
    ReadModelStaleError,
    SENTINEL_SCOPE,
    SOURCE,
    check_read_model_freshness,
    format_projection_report,
    graph_window_years,
    make_neo4j_driver,
    parse_json_map,
    project_all_profiles,
    project_v2_graph,
    rebuild_v2_graph,
)
from pipelines.v2_read_model import refresh_read_model
from tests.conftest import (
    make_sentinel_author,
    make_sentinel_mandate,
    make_sentinel_person,
    unidentified_supplier_id,
)

FOREIGN_PAYER_ID = 99999901
FOREIGN_SUPPLIER_KEY = "99999901000100"

CNPJ_SHARED = "99908001000100"
CNPJ_PUBLIC = "99908002000100"
CNPJ_BANCADA_ONLY = "99908003000100"
CNPJ_GLUED = "99908004000100"


def _row_hash(tag: str) -> str:
    return hashlib.sha256(f"v2-graph-{tag}".encode()).hexdigest()


def _snapshot_non_sentinel_neo4j(driver) -> dict[str, Any]:
    """Snapshot all non-sentinel Neo4j nodes and relationships so tests never mutate live data."""
    with driver.session() as session:
        rec = session.run(
            """
            RETURN
                count {
                    MATCH (n)
                    WHERE NOT coalesce(n.name, '') STARTS WITH 'ZZTEST'
                } AS non_sentinel_nodes,
                count {
                    MATCH (a)-[r]->(b)
                    WHERE NOT coalesce(a.name, '') STARTS WITH 'ZZTEST'
                      AND NOT coalesce(b.name, '') STARTS WITH 'ZZTEST'
                } AS non_sentinel_rels
            """
        ).single()
        return {
            "non_sentinel_nodes": int(rec["non_sentinel_nodes"]),
            "non_sentinel_rels": int(rec["non_sentinel_rels"]),
        }


def _cleanup_sentinel_neo4j(driver) -> None:
    with driver.session() as session:
        session.run(
            """
            MATCH (n)
            WHERE coalesce(n.name, '') STARTS WITH 'ZZTEST'
            DETACH DELETE n
            """
        ).consume()


def _seed_foreign_canary(driver) -> None:
    """Seed a pair outside the v2 namespace that reuses a v2 relationship type: the rebuild replaces
    only its own `:Person` / `:CollectiveAuthor` / `:Supplier` nodes, never anything else."""
    with driver.session() as session:
        session.run(
            """
            MERGE (d:ZZTestForeign {id: $leg_dep})
            SET d.name = 'ZZTEST FOREIGN PAYER', d.party = 'PT', d.state = 'BA'
            MERGE (b:ZZTestForeign {key: $leg_ben})
            SET b.name = 'ZZTEST FOREIGN SUPPLIER', b.uf = 'BA'
            MERGE (d)-[r1:SENT_AMENDMENT]->(b)
            SET r1.value = 42000.0
            MERGE (d)-[r2:PAID_CEAP]->(b)
            SET r2.total_net_value = 1500.0, r2.expense_count = 3
            """,
            leg_dep=FOREIGN_PAYER_ID,
            leg_ben=FOREIGN_SUPPLIER_KEY,
        ).consume()


def _assert_foreign_canary_intact(driver) -> None:
    with driver.session() as session:
        rec = session.run(
            """
            MATCH (d:ZZTestForeign {id: $leg_dep})-[r1:SENT_AMENDMENT]->(b:ZZTestForeign {key: $leg_ben})
            MATCH (d)-[r2:PAID_CEAP]->(b)
            RETURN d.name AS d_name, b.name AS b_name, r1.value AS am_val, r2.total_net_value AS ceap_val
            """,
            leg_dep=FOREIGN_PAYER_ID,
            leg_ben=FOREIGN_SUPPLIER_KEY,
        ).single()
        assert rec is not None, "foreign (:ZZTestForeign) canary outside the v2 namespace was deleted"
        assert rec["d_name"] == "ZZTEST FOREIGN PAYER"
        assert rec["b_name"] == "ZZTEST FOREIGN SUPPLIER"
        assert float(rec["am_val"]) == 42000.0
        assert float(rec["ceap_val"]) == 1500.0


@pytest.fixture
def v2_graph_env(v2_engine):
    driver = make_neo4j_driver()
    _seed_foreign_canary(driver)
    _cleanup_sentinel_neo4j(driver)
    before_neo4j = _snapshot_non_sentinel_neo4j(driver)
    _seed_foreign_canary(driver)
    bb_created = False
    with v2_engine.begin() as conn:
        bb_id = conn.execute(
            text("SELECT id FROM supplier WHERE cnpj = :c"),
            {"c": BANCO_DO_BRASIL_CNPJ},
        ).scalar_one_or_none()
        if bb_id is None:
            bb_id = conn.execute(
                text(
                    "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf) "
                    "VALUES (:nk, 'public_entity', :c, 'BANCO DO BRASIL SA', 'DF') RETURNING id"
                ),
                {"nk": f"cnpj:{BANCO_DO_BRASIL_CNPJ}", "c": BANCO_DO_BRASIL_CNPJ},
            ).scalar_one()
            bb_created = True
    try:
        yield v2_engine, driver, bb_id
    finally:
        try:
            _assert_foreign_canary_intact(driver)
            _cleanup_sentinel_neo4j(driver)
            if bb_created:
                with v2_engine.begin() as conn:
                    conn.execute(
                        text("DELETE FROM amendment_payment WHERE source_file LIKE 'TEST-%'")
                    )
                    conn.execute(
                        text("DELETE FROM quota_expense WHERE source_file LIKE 'TEST-%'")
                    )
                    conn.execute(
                        text("DELETE FROM supplier WHERE id = :id"),
                        {"id": bb_id},
                    )
            after_neo4j = _snapshot_non_sentinel_neo4j(driver)
            assert after_neo4j == before_neo4j, (
                f"NON-SENTINEL NEO4J MUTATED by test: {before_neo4j} -> {after_neo4j}"
            )
        finally:
            driver.close()


def _seed_v2_graph_scenario(engine, bb_supplier_id: int) -> dict[str, Any]:
    """Seed a comprehensive v2 sentinel dataset covering all node/edge types and CC-2 exclusions."""
    p_dep = make_sentinel_person(engine, "ZZTEST GRAPH DEPUTADA", date(1900, 1, 1))
    p_sen = make_sentinel_person(engine, "ZZTEST GRAPH SENADOR", date(1900, 1, 2))
    p_cross = make_sentinel_person(engine, "ZZTEST GRAPH CRUZADO", date(1900, 1, 3))

    m_dep = make_sentinel_mandate(
        engine, p_dep, house="camara", member_id="999801", legislature=57,
        start_date=date(2095, 2, 1), end_date=date(2099, 1, 31), display_name="ZZTEST GRAPH DEPUTADA",
    )
    m_sen = make_sentinel_mandate(
        engine, p_sen, house="senado", member_id="999802", legislature=57,
        start_date=date(2095, 2, 1), end_date=date(2103, 1, 31), display_name="ZZTEST GRAPH SENADOR",
    )
    m_cross_cam = make_sentinel_mandate(
        engine, p_cross, house="camara", member_id="999803", legislature=56,
        start_date=date(2091, 2, 1), end_date=date(2095, 1, 31), display_name="ZZTEST GRAPH CRUZADO CAM",
    )
    m_cross_sen = make_sentinel_mandate(
        engine, p_cross, house="senado", member_id="999804", legislature=57,
        start_date=date(2095, 2, 1), end_date=date(2103, 1, 31), display_name="ZZTEST GRAPH CRUZADO",
    )

    with engine.begin() as conn:
        conn.execute(text("UPDATE mandate SET party = 'PT', uf = 'BA' WHERE id = :id"), {"id": m_dep})
        conn.execute(text("UPDATE mandate SET party = 'NOVO', uf = 'ES' WHERE id = :id"), {"id": m_sen})
        conn.execute(text("UPDATE mandate SET party = 'PSB', uf = 'ES' WHERE id = :id"), {"id": m_cross_cam})
        conn.execute(text("UPDATE mandate SET party = 'PODE', uf = 'ES' WHERE id = :id"), {"id": m_cross_sen})

    au_dep = make_sentinel_author(
        engine, "9998101", kind="deputy", display_name="ZZTEST GRAPH DEPUTADA",
        uf="BA", person_id=p_dep, house="camara",
    )
    au_sen = make_sentinel_author(
        engine, "9998102", kind="senator", display_name="ZZTEST GRAPH SENADOR",
        uf="ES", person_id=p_sen, house="senado",
    )
    au_cross_cam = make_sentinel_author(
        engine, "9998103", kind="deputy", display_name="ZZTEST GRAPH CRUZADO",
        uf="ES", person_id=p_cross, house="camara",
    )
    au_cross_sen = make_sentinel_author(
        engine, "9998104", kind="senator", display_name="ZZTEST GRAPH CRUZADO",
        uf="ES", person_id=p_cross, house="senado",
    )
    au_unres = make_sentinel_author(
        engine, "9998105", kind="person_unresolved", display_name="ZZTEST AUTOR SEM PESSOA",
    )
    au_bancada = make_sentinel_author(
        engine, "9998106", kind="bancada", display_name="ZZTEST BANCADA BA", uf="BA",
    )
    au_comissao = make_sentinel_author(
        engine, "9998107", kind="comissao", display_name="ZZTEST COMISSAO SAUDE",
    )
    au_relator = make_sentinel_author(
        engine, "9998108", kind="relator", display_name="ZZTEST RELATOR GERAL",
    )

    with engine.begin() as conn:
        s_shared = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'company', :c, 'ZZTEST GRAPH COMPARTILHADA LTDA', 'BA', 'SALVADOR') RETURNING id"
            ),
            {"nk": f"cnpj:{CNPJ_SHARED}", "c": CNPJ_SHARED},
        ).scalar_one()
        s_public = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'public_entity', :c, 'ZZTEST GRAPH MUNICIPIO VITORIA', 'ES', 'VITORIA') RETURNING id"
            ),
            {"nk": f"cnpj:{CNPJ_PUBLIC}", "c": CNPJ_PUBLIC},
        ).scalar_one()
        s_bancada_only = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'company', :c, 'ZZTEST GRAPH SO BANCADA LTDA', 'BA', 'FEIRA') RETURNING id"
            ),
            {"nk": f"cnpj:{CNPJ_BANCADA_ONLY}", "c": CNPJ_BANCADA_ONLY},
        ).scalar_one()
        s_glued = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'company', :c, :n, 'ES', 'SERRA') RETURNING id"
            ),
            {"nk": f"cnpj:{CNPJ_GLUED}", "c": CNPJ_GLUED, "n": f"ZZTEST GRAPH GLUED LTDA - CNPJ: {CNPJ_GLUED}"},
        ).scalar_one()
        s_airline = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, canonical_name) "
                "VALUES ('airline:ZZTEST GRAPH LINHAS AEREAS', 'airline_no_cnpj', 'ZZTEST GRAPH LINHAS AEREAS') "
                "RETURNING id"
            )
        ).scalar_one()
        s_indiv = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, canonical_name, mandate_id) "
                "VALUES (:nk, 'individual_aggregate', 'PESSOA FISICA (AGREGADO)', :m) RETURNING id"
            ),
            {"nk": f"individual:mandate:{m_dep}", "m": m_dep},
        ).scalar_one()
        s_unid = unidentified_supplier_id(engine)

        def _am(code: str, am_type: str, author_id: int) -> int:
            return conn.execute(
                text(
                    "INSERT INTO amendment (code, type, author_id, year, function, locality) "
                    "VALUES (:c, :t, :a, 2099, '10', 'TEST') RETURNING id"
                ),
                {"c": code, "t": am_type, "a": author_id},
            ).scalar_one()

        am_dep_fd = _am("ZZTEST-G-1", "finalidade_definida", au_dep)
        am_dep_pix = _am("ZZTEST-G-2", "transferencia_especial", au_dep)
        am_sen_fd = _am("ZZTEST-G-3", "finalidade_definida", au_sen)
        am_cross_cam_fd = _am("ZZTEST-G-4", "finalidade_definida", au_cross_cam)
        am_cross_sen_pix = _am("ZZTEST-G-5", "transferencia_especial", au_cross_sen)
        am_unres_fd = _am("ZZTEST-G-6", "finalidade_definida", au_unres)
        am_bancada = _am("ZZTEST-G-7", "bancada", au_bancada)
        am_comissao = _am("ZZTEST-G-8", "comissao", au_comissao)
        am_relator = _am("ZZTEST-G-9", "relator", au_relator)

        payments = [
            # dep -> shared: finalidade_definida (500,000.00) + transferencia_especial (200,000.00) = 700,000.00
            ("p1", am_dep_fd, "finalidade_definida", date(2099, 3, 1), s_shared, Decimal("500000.00")),
            ("p2", am_dep_pix, "transferencia_especial", date(2099, 4, 1), s_shared, Decimal("200000.00")),
            # cross (camara author + senado author) -> public: 80,000.00 + (30,000.00 - 500.00 estorno) = 109,500.00
            ("p3", am_cross_cam_fd, "finalidade_definida", date(2099, 5, 1), s_public, Decimal("80000.00")),
            ("p4", am_cross_sen_pix, "transferencia_especial", date(2099, 6, 1), s_public, Decimal("30000.00")),
            ("p5", am_cross_sen_pix, "transferencia_especial", date(2099, 7, 1), s_public, Decimal("-500.00")),
            # sen -> glued: finalidade_definida 15,000.00 (< 1M and non-Pix: only in 'full')
            ("p6", am_sen_fd, "finalidade_definida", date(2099, 5, 1), s_glued, Decimal("15000.00")),
            # unresolved author -> public: finalidade_definida 40,000.00 (< 1M and non-Pix: only in 'full')
            ("p7", am_unres_fd, "finalidade_definida", date(2099, 8, 1), s_public, Decimal("40000.00")),
            # bancada -> bancada_only: bancada 1,200,000.00 (>= 1M: in 'full' and 'free_tier', not in 'pix')
            ("p8", am_bancada, "bancada", date(2099, 4, 1), s_bancada_only, Decimal("1200000.00")),
            # comissao -> shared: comissao 120,000.00 (< 1M and non-Pix: only in 'full')
            ("p9", am_comissao, "comissao", date(2099, 9, 1), s_shared, Decimal("1200000.00") - Decimal("1080000.00")),
            # relator -> shared: relator 60,000.00 (< 1M and non-Pix: only in 'full')
            ("p10", am_relator, "relator", date(2099, 10, 1), s_shared, Decimal("60000.00")),
            # CC-2 excluded: dep -> Banco do Brasil (must be excluded from graph)
            ("p11", am_dep_fd, "finalidade_definida", date(2099, 11, 1), bb_supplier_id, Decimal("999999.00")),
            # CC-2 excluded: dep -> unidentified bucket (must be excluded from graph)
            ("p12", am_dep_fd, "finalidade_definida", date(2099, 11, 1), s_unid, Decimal("12345.00")),
        ]
        for tag, am_id, ptype, month, sup_id, val in payments:
            conn.execute(
                text(
                    "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, "
                    "value_brl, source_file, source_row_hash) "
                    "VALUES (:a, :t, :m, :s, :v, 'TEST-v2-graph', :h)"
                ),
                {"a": am_id, "t": ptype, "m": month, "s": sup_id, "v": val, "h": _row_hash(tag)},
            )

        quotas = [
            # dep (camara) -> shared: 300.00 - 40.00 refund = 260.00 (2 expenses)
            ("q1", "camara", m_dep, "ZZTEST GRAPH DEPUTADA", s_shared, Decimal("300.00")),
            ("q2", "camara", m_dep, "ZZTEST GRAPH DEPUTADA", s_shared, Decimal("-40.00")),
            # cross (camara + senado) -> shared: 100.00 camara + 200.00 senado = 300.00
            ("q3", "camara", m_cross_cam, "ZZTEST GRAPH CRUZADO", s_shared, Decimal("100.00")),
            ("q4", "senado", m_cross_sen, "ZZTEST GRAPH CRUZADO", s_shared, Decimal("200.00")),
            # sen (senado) -> airline_no_cnpj: 1,234.56
            ("q5", "senado", m_sen, "ZZTEST GRAPH SENADOR", s_airline, Decimal("1234.56")),
            # sen (senado) -> glued: 50.00
            ("q6", "senado", m_sen, "ZZTEST GRAPH SENADOR", s_glued, Decimal("50.00")),
            # CC-2 excluded: dep -> individual_aggregate
            ("q7", "camara", m_dep, "ZZTEST GRAPH DEPUTADA", s_indiv, Decimal("800.00")),
            # CC-2 excluded: dep -> unidentified
            ("q8", "camara", m_dep, "ZZTEST GRAPH DEPUTADA", s_unid, Decimal("75.00")),
            # CC-2 excluded: dep -> Banco do Brasil
            ("q9", "camara", m_dep, "ZZTEST GRAPH DEPUTADA", bb_supplier_id, Decimal("55.00")),
            # Leadership quota row without mandate_id -> stays relational, no PAID_VIA_QUOTA edge
            ("q10", "camara", None, "LIDERANCA DO PT", s_shared, Decimal("99.00")),
        ]
        for tag, house, mandate_id, holder, sup_id, net in quotas:
            conn.execute(
                text(
                    "INSERT INTO quota_expense (house, mandate_id, holder_label, year, supplier_id, "
                    "net_brl, source_file, source_row_hash) "
                    "VALUES (:ho, :m, :hl, 2099, :s, :n, 'TEST-v2-graph', :h)"
                ),
                {"ho": house, "m": mandate_id, "hl": holder, "s": sup_id, "n": net, "h": _row_hash(tag)},
            )

    refresh_res = refresh_read_model(
        engine,
        partition_key="TEST-v2-graph-rm",
        supplier_key_pattern="cnpj:99908%",
        author_code_pattern="99981%",
    )
    assert refresh_res.ok, refresh_res.error

    return {
        "persons": {"dep": p_dep, "sen": p_sen, "cross": p_cross},
        "authors": {
            "dep": au_dep,
            "sen": au_sen,
            "cross_cam": au_cross_cam,
            "cross_sen": au_cross_sen,
            "unres": au_unres,
            "bancada": au_bancada,
            "comissao": au_comissao,
            "relator": au_relator,
        },
        "suppliers": {
            "shared": s_shared,
            "public": s_public,
            "bancada_only": s_bancada_only,
            "glued": s_glued,
            "airline": s_airline,
            "indiv": s_indiv,
            "unid": s_unid,
            "bb": bb_supplier_id,
        },
    }


def test_exact_projection_across_profiles_and_report(v2_graph_env):
    engine, _driver, bb_id = v2_graph_env
    _seed_v2_graph_scenario(engine, bb_id)

    projections = project_all_profiles(engine, ("full", "pix", "free_tier"), scope=SENTINEL_SCOPE)

    full = projections["full"]
    # Persons: dep, sen, cross (3)
    # CollectiveAuthors: unres, bancada, comissao, relator (4)
    # Suppliers: shared, public, bancada_only, glued, airline (5) — excludes bb, indiv, unid
    assert (full.person_count, full.collective_author_count, full.supplier_count) == (3, 4, 5)
    assert full.node_count == 12
    # SENT_AMENDMENT:
    # (dep->shared), (cross->public), (sen->glued), (unres->public),
    # (bancada->bancada_only), (comissao->shared), (relator->shared) = 7 edges (10 payments)
    # PAID_VIA_QUOTA:
    # (dep->shared), (cross->shared), (sen->airline), (sen->glued) = 4 edges (6 mandate expenses)
    assert (full.amendment_edge_count, full.quota_edge_count, full.relationship_count) == (7, 4, 11)
    assert full.combined_count == 23
    assert full.amendment_payment_count == 10
    assert full.quota_expense_count == 6
    assert full.amendment_brl == Decimal("2244500.00")
    assert full.quota_brl == Decimal("1844.56")
    assert full.budget is None

    free_tier = projections["free_tier"]
    # Keeps amendment pairs with total >= R$ 1M or transferencia_especial:
    # (dep->shared 700k with Pix), (cross->public 109.5k with Pix), (bancada->bancada_only 1.2M >= 1M)
    # Drops sen->glued (15k), unres->public (40k), comissao->shared (120k), relator->shared (60k)
    # Persons: dep, sen (via quota), cross (3); CollectiveAuthors: bancada (1); Suppliers: all 5
    assert (free_tier.person_count, free_tier.collective_author_count, free_tier.supplier_count) == (3, 1, 5)
    assert free_tier.node_count == 9
    assert (free_tier.amendment_edge_count, free_tier.quota_edge_count, free_tier.relationship_count) == (3, 4, 7)
    assert free_tier.combined_count == 16
    assert free_tier.amendment_brl == Decimal("2009500.00")
    assert free_tier.quota_brl == Decimal("1844.56")
    assert free_tier.budget == 190000 and free_tier.fits_budget()

    pix = projections["pix"]
    # Only transferencia_especial + quota -> no CollectiveAuthor has pix in this scenario (0)
    # Persons: dep, sen, cross (3); Suppliers: shared, public, glued (via quota), airline (via quota) (4)
    assert (pix.person_count, pix.collective_author_count, pix.supplier_count) == (3, 0, 4)
    assert pix.node_count == 7
    # SENT_AMENDMENT: (dep->shared 200k), (cross->public 29.5k) = 2 edges (3 payments)
    # PAID_VIA_QUOTA: 4 edges (6 expenses)
    assert (pix.amendment_edge_count, pix.quota_edge_count, pix.relationship_count) == (2, 4, 6)
    assert pix.combined_count == 13
    assert pix.amendment_brl == Decimal("229500.00")
    assert pix.quota_brl == Decimal("1844.56")
    assert pix.budget == 190000 and pix.fits_budget()

    md = format_projection_report(projections, fmt="markdown")
    assert "| `full` |" in md and "| `pix` |" in md and "| `free_tier` |" in md
    assert "### Excluded vs `full`" in md
    assert "`free_tier` vs `full`" in md and "`pix` vs `full`" in md
    js = format_projection_report(projections, fmt="json")
    assert '"free_tier"' in js and '"fits_budget": true' in js
    assert '"excluded_vs_full"' in js

    ft_diff = free_tier.diff_against_full(full)
    assert ft_diff["excluded_total_nodes"] == 3
    assert ft_diff["excluded_collective_authors_by_kind"] == {
        "bancada": 0,
        "comissao": 1,
        "relator": 1,
        "unknown": 0,
        "person_unresolved": 1,
    }
    assert ft_diff["excluded_sent_amendment_rels"] == 4
    assert ft_diff["excluded_amendment_brl"] == "235000.00"
    assert ft_diff["excluded_amendment_by_type"]["finalidade_definida"] == {
        "excluded_pairs": 2,
        "excluded_brl": "55000.00",
    }
    assert ft_diff["excluded_amendment_by_type"]["comissao"] == {
        "excluded_pairs": 1,
        "excluded_brl": "120000.00",
    }
    assert ft_diff["excluded_amendment_by_type"]["relator"] == {
        "excluded_pairs": 1,
        "excluded_brl": "60000.00",
    }

    pix_diff = pix.diff_against_full(full)
    assert pix_diff["excluded_total_nodes"] == 5
    assert pix_diff["excluded_suppliers_by_kind"] == {
        "company": 1,
        "public_entity": 0,
        "airline_no_cnpj": 0,
    }
    assert pix_diff["excluded_sent_amendment_rels"] == 5
    assert pix_diff["excluded_amendment_brl"] == "2015000.00"


def test_aggregate_correctness_constraints_and_cc2_exclusions(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)

    res = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert res.ok, res.error

    with driver.session() as session:
        # 1. Verify v2 uniqueness constraints exist
        constraints = {r["name"] for r in session.run("SHOW CONSTRAINTS").data()}
        assert {
            "v2_person_id",
            "v2_collective_author_id",
            "v2_supplier_id",
            "v2_supplier_natural_key",
            "v2_supplier_cnpj",
        } <= constraints

        # 2. Verify CC-2 exclusions in Neo4j
        excluded_count = session.run(
            """
            MATCH (s:Supplier)
            WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST'
              AND (s.cnpj = $bb OR s.kind IN ['individual_aggregate', 'unidentified'] OR s.supplier_id IN $excluded_ids)
            RETURN count(s) AS c
            """,
            bb=BANCO_DO_BRASIL_CNPJ,
            excluded_ids=[world["suppliers"]["bb"], world["suppliers"]["indiv"], world["suppliers"]["unid"]],
        ).single()["c"]
        assert excluded_count == 0

        # 3. Verify unresolved author is :CollectiveAuthor and NEVER :Person
        unres_person = session.run(
            "MATCH (p:Person {name: 'ZZTEST AUTOR SEM PESSOA'}) RETURN count(p) AS c"
        ).single()["c"]
        assert unres_person == 0
        unres_ca = session.run(
            "MATCH (a:CollectiveAuthor {author_id: $id}) RETURN a.kind AS kind, a.name AS name, a.siop_code AS code",
            id=world["authors"]["unres"],
        ).single()
        assert unres_ca is not None
        assert unres_ca["kind"] == "person_unresolved"
        assert unres_ca["name"] == "ZZTEST AUTOR SEM PESSOA"
        assert unres_ca["code"] == "9998105"

        # 4. Verify cross-house person node is unified with both roles and houses
        cross_node = session.run(
            "MATCH (p:Person {person_id: $id}) RETURN p",
            id=world["persons"]["cross"],
        ).single()["p"]
        assert cross_node["name"] == "ZZTEST GRAPH CRUZADO"
        assert cross_node["roles"] == ["deputy", "senator"]
        assert cross_node["houses"] == ["camara", "senado"]
        assert cross_node["house"] == "senado"
        assert cross_node["party"] == "PODE"
        assert cross_node["uf"] == "ES"
        assert cross_node["camara_id"] == 999803
        assert cross_node["camara_ids"] == [999803]

        # 5. Verify :Beneficiary:Supplier labels, glued-digit stripping, airline_no_cnpj, and no pre-v2 cnpj_cpf key
        glued_node = session.run(
            "MATCH (s:Beneficiary:Supplier {supplier_id: $id}) RETURN s, labels(s) AS labels",
            id=world["suppliers"]["glued"],
        ).single()
        assert set(glued_node["labels"]) >= {"Beneficiary", "Supplier"}
        assert glued_node["s"]["name"] == "ZZTEST GRAPH GLUED LTDA"
        assert glued_node["s"]["cnpj"] == CNPJ_GLUED
        assert "cnpj_cpf" not in glued_node["s"]

        airline_node = session.run(
            "MATCH (s:Beneficiary:Supplier {supplier_id: $id}) RETURN s",
            id=world["suppliers"]["airline"],
        ).single()["s"]
        assert airline_node["kind"] == "airline_no_cnpj"
        assert airline_node.get("cnpj") is None
        assert airline_node["natural_key"] == "airline:ZZTEST GRAPH LINHAS AEREAS"

        # 6. Verify pair-aggregated SENT_AMENDMENT edge for cross-house person -> public entity (with estorno)
        am_edge = session.run(
            """
            MATCH (p:Person {person_id: $pid})-[r:SENT_AMENDMENT]->(s:Supplier {supplier_id: $sid})
            RETURN r
            """,
            pid=world["persons"]["cross"],
            sid=world["suppliers"]["public"],
        ).single()["r"]
        assert float(am_edge["value_brl"]) == pytest.approx(109500.00)
        assert am_edge["edge_count"] == 3
        assert am_edge["years"] == [2099]
        assert am_edge["types"] == ["finalidade_definida", "transferencia_especial"]
        assert parse_json_map(am_edge["by_type"]) == {
            "finalidade_definida": 80000.0,
            "transferencia_especial": 29500.0,
        }
        assert float(am_edge["finalidade_definida_brl"]) == pytest.approx(80000.0)
        assert float(am_edge["transferencia_especial_brl"]) == pytest.approx(29500.0)

        # 7. Verify pair-aggregated PAID_VIA_QUOTA edge for cross-house person -> shared supplier
        q_edge = session.run(
            """
            MATCH (p:Person {person_id: $pid})-[r:PAID_VIA_QUOTA]->(s:Supplier {supplier_id: $sid})
            RETURN r
            """,
            pid=world["persons"]["cross"],
            sid=world["suppliers"]["shared"],
        ).single()["r"]
        assert float(q_edge["value_brl"]) == pytest.approx(300.0)
        assert q_edge["expense_count"] == 2
        assert q_edge["years"] == [2099]
        assert q_edge["houses"] == ["camara", "senado"]
        assert parse_json_map(q_edge["by_house"]) == {"camara": 100.0, "senado": 200.0}
        assert float(q_edge["camara_brl"]) == pytest.approx(100.0)
        assert float(q_edge["senado_brl"]) == pytest.approx(200.0)


def test_graph_totals_equal_postgres_and_partition_published(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    _seed_v2_graph_scenario(engine, bb_id)

    res = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert res.ok, res.error

    with engine.connect() as conn:
        pg_am = conn.execute(
            text("""
                SELECT coalesce(sum(p.value_brl), 0) AS total_brl, count(*) AS cnt
                FROM amendment_payment p
                JOIN amendment a ON a.id = p.amendment_id
                JOIN supplier s ON s.id = p.beneficiary_supplier_id
                WHERE p.source_file LIKE 'TEST-%' AND a.year = 2099
                  AND supplier_graph_eligible(s.kind, s.cnpj)
            """)
        ).one()
        pg_q = conn.execute(
            text("""
                SELECT coalesce(sum(q.net_brl), 0) AS total_brl, count(*) AS cnt
                FROM quota_expense q
                JOIN mandate m ON m.id = q.mandate_id
                JOIN supplier s ON s.id = q.supplier_id
                WHERE q.source_file LIKE 'TEST-%'
                  AND supplier_graph_eligible(s.kind, s.cnpj)
            """)
        ).one()
        part = conn.execute(
            text("""
                SELECT profile, status, source_rows, persisted_rows, source_sum_brl, persisted_sum_brl
                FROM dataset_partition
                WHERE source = :src AND partition_key = :pk
                ORDER BY id DESC LIMIT 1
            """),
            {"src": SOURCE, "pk": SENTINEL_SCOPE.partition_key},
        ).one()

    with driver.session() as session:
        neo_am = session.run(
            """
            MATCH ()-[r:SENT_AMENDMENT]->(s:Supplier)
            WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST'
            RETURN coalesce(sum(toInteger(round(r.value_brl * 100))), 0) AS centavos,
                   coalesce(sum(r.edge_count), 0) AS cnt
            """
        ).single()
        neo_q = session.run(
            """
            MATCH ()-[r:PAID_VIA_QUOTA]->(s:Supplier)
            WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST'
            RETURN coalesce(sum(toInteger(round(r.value_brl * 100))), 0) AS centavos,
                   coalesce(sum(r.expense_count), 0) AS cnt
            """
        ).single()

    assert Decimal(neo_am["centavos"]) / Decimal(100) == pg_am.total_brl
    assert int(neo_am["cnt"]) == pg_am.cnt
    assert Decimal(neo_q["centavos"]) / Decimal(100) == pg_q.total_brl
    assert int(neo_q["cnt"]) == pg_q.cnt
    assert part.profile == "full" and part.status == "ok"
    assert part.source_rows == part.persisted_rows == 23
    assert part.source_sum_brl == part.persisted_sum_brl == pg_am.total_brl + pg_q.total_brl


def test_idempotent_rebuild_and_stale_removal(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)

    first = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    second = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert first.ok and second.ok
    assert first.persisted_rows == second.persisted_rows == 23
    assert first.persisted_sum == second.persisted_sum

    # Switching from 'full' to 'pix' removes bancada/comissao/relator/unresolved CollectiveAuthors
    # and the bancada_only supplier node
    pix_res = rebuild_v2_graph(engine, driver, profile="pix", scope=SENTINEL_SCOPE)
    assert pix_res.ok, pix_res.error
    assert pix_res.persisted_rows == 13  # 7 nodes + 6 rels

    with driver.session() as session:
        stale_sup = session.run(
            "MATCH (s:Supplier {supplier_id: $id}) RETURN count(s) AS c",
            id=world["suppliers"]["bancada_only"],
        ).single()["c"]
        stale_ca = session.run(
            "MATCH (a:CollectiveAuthor) WHERE coalesce(a.name, '') STARTS WITH 'ZZTEST' RETURN count(a) AS c"
        ).single()["c"]
    assert stale_sup == 0
    assert stale_ca == 0


def test_refusal_before_mutation_when_budget_exceeded(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    _seed_v2_graph_scenario(engine, bb_id)

    initial = rebuild_v2_graph(engine, driver, profile="free_tier", scope=SENTINEL_SCOPE)
    assert initial.ok and initial.persisted_rows == 16  # 9 nodes + 7 rels

    # Refuse on combined budget cap (projected 23 entities > budget 10)
    with pytest.raises(GraphBudgetExceededError) as exc_info:
        rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE, budget=10)
    assert exc_info.value.projection.combined_count == 23
    assert exc_info.value.result is not None and not exc_info.value.result.ok

    # Prior free_tier graph in Neo4j is completely untouched
    with driver.session() as session:
        counts = session.run(
            """
            RETURN
                count { MATCH (n) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) AND coalesce(n.name, '') STARTS WITH 'ZZTEST' } AS nodes,
                count { MATCH ()-[r:SENT_AMENDMENT|PAID_VIA_QUOTA]->(s:Supplier) WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST' } AS rels
            """
        ).single()
    assert (int(counts["nodes"]), int(counts["rels"])) == (9, 7)


def test_refusal_before_mutation_when_read_model_stale(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    _seed_v2_graph_scenario(engine, bb_id)

    # 1. Establish an initial valid 'free_tier' graph in Neo4j (9 nodes, 7 rels)
    initial = rebuild_v2_graph(engine, driver, profile="free_tier", scope=SENTINEL_SCOPE)
    assert initial.ok and initial.persisted_rows == 16

    # 2. Add an amendment payment for a new graph-eligible supplier WITHOUT refreshing supplier_totals
    stale_cnpj = "99908099000199"
    with engine.begin() as conn:
        stale_sup_id = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'company', :c, 'ZZTEST GRAPH STALE SUPPLIER LTDA', 'BA', 'SALVADOR') "
                "RETURNING id"
            ),
            {"nk": f"cnpj:{stale_cnpj}", "c": stale_cnpj},
        ).scalar_one()
        am_id = conn.execute(
            text("SELECT id FROM amendment WHERE code = 'ZZTEST-G-1'")
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, "
                "value_brl, source_file, source_row_hash) "
                "VALUES (:a, 'finalidade_definida', '2099-01-01', :s, 50000.00, 'TEST-v2-graph', :h)"
            ),
            {"a": am_id, "s": stale_sup_id, "h": _row_hash("stale-sup-payment")},
        )

    # 3. Verify supplier is graph-eligible and missing from supplier_totals (payer_count IS NULL)
    with engine.connect() as conn:
        missing = conn.execute(
            text("SELECT count(*) FROM supplier_totals WHERE supplier_id = :id"),
            {"id": stale_sup_id},
        ).scalar_one()
        assert missing == 0

    # 4. Attempt rebuild: must refuse before touching Neo4j, with clear message to run 'make read-model-v2'
    with pytest.raises(ReadModelStaleError) as exc_info:
        rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert "make read-model-v2" in str(exc_info.value)
    assert exc_info.value.result is not None
    assert not exc_info.value.result.ok
    assert "make read-model-v2" in exc_info.value.result.error
    assert exc_info.value.stale_supplier_ids == (stale_sup_id,)

    # 5. Prior free_tier graph in Neo4j is completely untouched
    with driver.session() as session:
        counts = session.run(
            """
            RETURN
                count { MATCH (n) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) AND coalesce(n.name, '') STARTS WITH 'ZZTEST' } AS nodes,
                count { MATCH ()-[r:SENT_AMENDMENT|PAID_VIA_QUOTA]->(s:Supplier) WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST' } AS rels
            """
        ).single()
    assert (int(counts["nodes"]), int(counts["rels"])) == (9, 7)

    # 6. Now refresh read model: rebuild must now succeed
    refresh_res = refresh_read_model(
        engine,
        partition_key="TEST-v2-graph-rm-resync",
        supplier_key_pattern="cnpj:99908%",
        author_code_pattern="99981%",
    )
    assert refresh_res.ok, refresh_res.error

    after_resync = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert after_resync.ok
    with driver.session() as session:
        synced_node = session.run(
            "MATCH (s:Supplier {supplier_id: $id}) RETURN s.name AS name, s.payer_count AS payers",
            id=stale_sup_id,
        ).single()
    assert synced_node is not None
    assert synced_node["name"] == "ZZTEST GRAPH STALE SUPPLIER LTDA"
    assert synced_node["payers"] == 1


def test_prior_graph_preserved_on_reconciliation_or_mid_tx_failure(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)

    # 1. Establish a valid 'pix' graph in Neo4j (7 nodes, 6 rels)
    base = rebuild_v2_graph(engine, driver, profile="pix", scope=SENTINEL_SCOPE)
    assert base.ok and base.persisted_rows == 13

    # 2. Attempt to rebuild 'full', but corrupt a relationship value inside tx before reconciliation
    def _corrupt_edge_value(tx) -> None:
        tx.run(
            """
            MATCH ()-[r:SENT_AMENDMENT]->(s:Supplier {supplier_id: $sid})
            SET r.value_brl = r.value_brl + 999.99
            """,
            sid=world["suppliers"]["shared"],
        ).consume()

    failed_rec = rebuild_v2_graph(
        engine, driver, profile="full", scope=SENTINEL_SCOPE, before_commit=_corrupt_edge_value
    )
    assert not failed_rec.ok
    assert failed_rec.error is not None and "ReconciliationError" in failed_rec.error

    # 3. Attempt to rebuild 'full', but inject a Banco do Brasil :Supplier node inside tx
    def _inject_banco_do_brasil(tx) -> None:
        tx.run(
            """
            CREATE (:Beneficiary:Supplier {
                supplier_id: -999,
                natural_key: 'cnpj:00000000000191',
                cnpj: $bb,
                name: 'ZZTEST BANCO DO BRASIL SA',
                canonical_name: 'BANCO DO BRASIL SA',
                kind: 'public_entity',
                payer_count: 1
            })
            """,
            bb=BANCO_DO_BRASIL_CNPJ,
        ).consume()

    with pytest.raises(ReconciliationError):
        rebuild_v2_graph(
            engine,
            driver,
            profile="full",
            scope=SENTINEL_SCOPE,
            before_commit=_inject_banco_do_brasil,
            raise_on_error=True,
        )

    # 4. Verify the prior 'pix' graph (7 nodes, 6 rels, sum 231,344.56) is 100% preserved in Neo4j
    with engine.connect() as conn:
        pix_proj = project_v2_graph(conn, get_profile("pix"), scope=SENTINEL_SCOPE)
    with driver.session() as session:
        counts = session.run(
            """
            RETURN
                count { MATCH (n) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) AND coalesce(n.name, '') STARTS WITH 'ZZTEST' } AS nodes,
                count { MATCH ()-[r:SENT_AMENDMENT|PAID_VIA_QUOTA]->(s:Supplier) WHERE coalesce(s.name, '') STARTS WITH 'ZZTEST' } AS rels
            """
        ).single()
    assert (int(counts["nodes"]), int(counts["rels"])) == (pix_proj.node_count, pix_proj.relationship_count)


def test_rebuild_fails_fast_when_advisory_lock_held(v2_graph_env):
    engine, driver, _bb_id = v2_graph_env
    with advisory_lock(engine, LOCK_NAME):
        with pytest.raises(LoadInProgressError):
            rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)


# --- graph year window (ADR-022 CC-6, option B; profiles.yaml graph.window) -------------------------

CNPJ_PRIOR_ONLY = "99908005000100"


def _seed_prior_year_rows(engine, world: dict[str, Any]) -> dict[str, int]:
    """Add 2098 facts to the 2099 scenario: new pairs only in 2098 plus 2098 money on existing pairs."""
    p_old = make_sentinel_person(engine, "ZZTEST GRAPH ANTIGO", date(1900, 1, 4))
    m_old = make_sentinel_mandate(
        engine, p_old, house="camara", member_id="999805", legislature=56,
        start_date=date(2091, 2, 1), end_date=date(2095, 1, 31), display_name="ZZTEST GRAPH ANTIGO",
    )
    au_old = make_sentinel_author(
        engine, "9998109", kind="deputy", display_name="ZZTEST GRAPH ANTIGO",
        uf="BA", person_id=p_old, house="camara",
    )
    with engine.begin() as conn:
        s_old = conn.execute(
            text(
                "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, uf, municipality) "
                "VALUES (:nk, 'company', :c, 'ZZTEST GRAPH SO ANO ANTERIOR LTDA', 'BA', 'ILHEUS') RETURNING id"
            ),
            {"nk": f"cnpj:{CNPJ_PRIOR_ONLY}", "c": CNPJ_PRIOR_ONLY},
        ).scalar_one()
        am_old = conn.execute(
            text(
                "INSERT INTO amendment (code, type, author_id, year, function, locality) "
                "VALUES ('ZZTEST-G-10', 'finalidade_definida', :a, 2099, '10', 'TEST') RETURNING id"
            ),
            {"a": au_old},
        ).scalar_one()
        am_dep = conn.execute(
            text("SELECT id FROM amendment WHERE code = 'ZZTEST-G-1'")
        ).scalar_one()
        for tag, am_id, month, sup_id, val in [
            ("old1", am_old, date(2098, 3, 1), s_old, Decimal("25000.00")),
            ("old2", am_dep, date(2098, 4, 1), world["suppliers"]["shared"], Decimal("7000.00")),
        ]:
            conn.execute(
                text(
                    "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, "
                    "value_brl, source_file, source_row_hash) "
                    "VALUES (:a, 'finalidade_definida', :m, :s, :v, 'TEST-v2-graph', :h)"
                ),
                {"a": am_id, "m": month, "s": sup_id, "v": val, "h": _row_hash(tag)},
            )
        m_dep = conn.execute(
            text("SELECT mandate_id FROM quota_expense WHERE source_row_hash = :h"),
            {"h": _row_hash("q1")},
        ).scalar_one()
        for tag, mid, holder, sup_id, net in [
            ("oldq1", m_old, "ZZTEST GRAPH ANTIGO", s_old, Decimal("10.00")),
            ("oldq2", m_dep, "ZZTEST GRAPH DEPUTADA", world["suppliers"]["shared"], Decimal("5.00")),
        ]:
            conn.execute(
                text(
                    "INSERT INTO quota_expense (house, mandate_id, holder_label, year, supplier_id, "
                    "net_brl, source_file, source_row_hash) "
                    "VALUES ('camara', :m, :hl, 2098, :s, :n, 'TEST-v2-graph', :h)"
                ),
                {"m": mid, "hl": holder, "s": sup_id, "n": net, "h": _row_hash(tag)},
            )
    refresh_res = refresh_read_model(
        engine,
        partition_key="TEST-v2-graph-rm",
        supplier_key_pattern="cnpj:99908%",
        author_code_pattern="99981%",
    )
    assert refresh_res.ok, refresh_res.error
    return {"person": p_old, "supplier": s_old}


def _windowed(profile_name: str, latest_years: int | None, budget: int | None = ...):
    base = get_profile(profile_name)
    graph = replace(base.graph, window_latest_years=latest_years)
    if budget is not ...:
        graph = replace(graph, budget=budget)
    return replace(base, graph=graph)


def _project(engine, profile):
    with engine.connect() as conn:
        return project_v2_graph(conn, profile, scope=SENTINEL_SCOPE)


def test_window_keeps_only_the_latest_years_and_what_they_reach(v2_graph_env):
    engine, _driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    prior = _seed_prior_year_rows(engine, world)

    with engine.connect() as conn:
        assert graph_window_years(conn, _windowed("full", 1), scope=SENTINEL_SCOPE) == (2099,)
        assert graph_window_years(conn, _windowed("full", 2), scope=SENTINEL_SCOPE) == (2098, 2099)
        assert graph_window_years(conn, _windowed("full", 5), scope=SENTINEL_SCOPE) == (2098, 2099)
        assert graph_window_years(conn, _windowed("full", None), scope=SENTINEL_SCOPE) is None

    one = _project(engine, _windowed("full", 1))
    assert one.window_years == (2099,)
    # Identical to the 2099-only scenario: nothing that exists only in 2098 reaches the graph.
    assert (one.person_count, one.collective_author_count, one.supplier_count) == (3, 4, 5)
    assert (one.amendment_edge_count, one.quota_edge_count) == (7, 4)
    assert one.amendment_brl == Decimal("2244500.00") and one.quota_brl == Decimal("1844.56")
    assert one.amendment_payment_count == 10 and one.quota_expense_count == 6
    assert prior["person"] not in {p.person_id for p in one.persons}
    assert prior["supplier"] not in {s.supplier_id for s in one.suppliers}
    assert all(set(e.years) == {2099} for e in one.amendment_edges)
    assert all(set(e.years) == {2099} for e in one.quota_edges)

    two = _project(engine, _windowed("full", 2))
    assert two.window_years == (2098, 2099)
    # The 2098 facts add one person, one supplier, two pairs and money on two existing pairs.
    assert (two.person_count, two.collective_author_count, two.supplier_count) == (4, 4, 6)
    assert (two.amendment_edge_count, two.quota_edge_count) == (8, 5)
    assert two.amendment_brl == Decimal("2276500.00") and two.quota_brl == Decimal("1859.56")
    assert prior["person"] in {p.person_id for p in two.persons}
    assert prior["supplier"] in {s.supplier_id for s in two.suppliers}
    assert any(2098 in e.years and 2099 in e.years for e in two.amendment_edges)


def test_window_applies_pair_rule_to_windowed_totals(v2_graph_env):
    engine, _driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    _seed_prior_year_rows(engine, world)
    # free_tier keeps pairs >= R$ 1M or Especiais; the old-year pair (25,000, non-Especial) never qualifies
    # but dep->shared keeps its Especial pair, whose total counts the windowed years only.
    free_one = _project(engine, _windowed("free_tier", 1))
    free_all = _project(engine, _windowed("free_tier", None))
    dep_shared_one = next(
        e for e in free_one.amendment_edges
        if e.author_id == world["persons"]["dep"] and e.supplier_id == world["suppliers"]["shared"]
    )
    dep_shared_all = next(
        e for e in free_all.amendment_edges
        if e.author_id == world["persons"]["dep"] and e.supplier_id == world["suppliers"]["shared"]
    )
    assert dep_shared_one.value_brl == Decimal("700000.00") and dep_shared_one.years == (2099,)
    assert dep_shared_all.value_brl == Decimal("707000.00") and dep_shared_all.years == (2098, 2099)
    assert free_one.window_years == (2099,) and free_all.window_years is None


def test_window_no_window_profiles_are_unchanged(v2_graph_env):
    engine, _driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    _seed_prior_year_rows(engine, world)
    for name in ("full", "pix"):
        proj = _project(engine, get_profile(name))
        assert proj.window_years is None
        assert proj.stats()["window_years"] is None
    full = _project(engine, get_profile("full"))
    assert (full.person_count, full.supplier_count) == (4, 6)
    assert full.amendment_brl == Decimal("2276500.00")
    # The committed free_tier profile is windowed to the latest year.
    assert get_profile("free_tier").graph.window_latest_years == 1
    assert _project(engine, get_profile("free_tier")).window_years == (2099,)


def test_window_budget_is_checked_on_the_windowed_projection(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    prior = _seed_prior_year_rows(engine, world)

    windowed = _windowed("full", 1, budget=25)
    unwindowed = _windowed("full", None, budget=25)
    assert _project(engine, windowed).combined_count == 23
    assert _project(engine, unwindowed).combined_count == 27

    with pytest.raises(GraphBudgetExceededError) as exc_info:
        rebuild_v2_graph(engine, driver, profile=unwindowed, scope=SENTINEL_SCOPE)
    assert exc_info.value.projection.combined_count == 27

    res = rebuild_v2_graph(engine, driver, profile=windowed, scope=SENTINEL_SCOPE)
    assert res.ok, res.error
    assert res.persisted_rows == 23
    with driver.session() as session:
        old_person = session.run(
            "MATCH (p:Person {person_id: $id}) RETURN count(p) AS c", id=prior["person"]
        ).single()["c"]
        old_supplier = session.run(
            "MATCH (s:Supplier {cnpj: $c}) RETURN count(s) AS c", c=CNPJ_PRIOR_ONLY
        ).single()["c"]
    assert old_person == 0 and old_supplier == 0


def test_window_years_are_recorded_on_the_published_projection(v2_graph_env):
    engine, driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    _seed_prior_year_rows(engine, world)

    res = rebuild_v2_graph(engine, driver, profile=_windowed("full", 1), scope=SENTINEL_SCOPE)
    assert res.ok, res.error
    assert res.stats["window_years"] == [2099]

    def _latest_stats():
        with engine.connect() as conn:
            return conn.execute(
                text("SELECT stats FROM dataset_partition WHERE source = :s AND partition_key = :k "
                     "ORDER BY id DESC LIMIT 1"),
                {"s": SOURCE, "k": SENTINEL_SCOPE.partition_key},
            ).scalar_one()

    assert _latest_stats()["window_years"] == [2099]
    res = rebuild_v2_graph(engine, driver, profile="full", scope=SENTINEL_SCOPE)
    assert res.ok, res.error
    assert _latest_stats()["window_years"] is None


# --- window anchor: the newest year counts only once it reaches month 7 (CC-6 follow-up) -----------

def test_select_window_years_threshold_both_sides():
    from pipelines.v2_graph_loader import GRAPH_WINDOW_MIN_MONTH, select_window_years

    assert GRAPH_WINDOW_MIN_MONTH == 7
    # Nov 2026 -> 2026; Jan-Jun 2027 -> previous year; Jul 2027 onward -> 2027.
    assert select_window_years({2025: 12, 2026: 11}, 1) == (2026,)
    assert select_window_years({2026: 12, 2027: 1}, 1) == (2026,)
    assert select_window_years({2026: 12, 2027: 5}, 1) == (2026,)
    assert select_window_years({2026: 12, 2027: 6}, 1) == (2026,)
    assert select_window_years({2026: 12, 2027: 7}, 1) == (2027,)
    assert select_window_years({2026: 12, 2027: 12}, 1) == (2027,)


def test_select_window_years_counts_back_from_the_chosen_year():
    from pipelines.v2_graph_loader import select_window_years

    data = {2024: 12, 2025: 12, 2026: 12, 2027: 3}
    assert select_window_years(data, 1) == (2026,)
    assert select_window_years(data, 2) == (2025, 2026)
    assert select_window_years(data, 5) == (2024, 2025, 2026)  # the young 2027 never joins
    assert select_window_years({**data, 2027: 6}, 2) == (2025, 2026)
    assert select_window_years({**data, 2027: 7}, 2) == (2026, 2027)
    # Years absent from the data are not counted (gap): the N most recent years that exist.
    assert select_window_years({2020: 12, 2022: 12}, 2) == (2020, 2022)


def test_select_window_years_edge_cases():
    from pipelines.v2_graph_loader import select_window_years

    # A young newest year is kept when no earlier year exists (nothing to fall back to).
    assert select_window_years({2027: 2}, 1) == (2027,)
    assert select_window_years({}, 1) == ()
    # A year with no month information has no data month: it does not reach the threshold.
    assert select_window_years({2026: 12, 2027: None}, 1) == (2026,)


def _add_young_year(engine, world, *, amendment_month: int | None, quota_month: int | None) -> None:
    """Add 2100 facts (a year newer than the 2099 scenario) with the given latest data months."""
    with engine.begin() as conn:
        am_id = conn.execute(text("SELECT id FROM amendment WHERE code = 'ZZTEST-G-1'")).scalar_one()
        m_dep = conn.execute(
            text("SELECT mandate_id FROM quota_expense WHERE source_row_hash = :h"), {"h": _row_hash("q1")}
        ).scalar_one()
        if amendment_month is not None:
            conn.execute(
                text(
                    "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, "
                    "value_brl, source_file, source_row_hash) "
                    "VALUES (:a, 'finalidade_definida', :m, :s, 1000.00, 'TEST-v2-graph', :h)"
                ),
                {"a": am_id, "m": date(2100, amendment_month, 1), "s": world["suppliers"]["shared"],
                 "h": _row_hash(f"young-a-{amendment_month}")},
            )
        if quota_month is not None:
            conn.execute(
                text(
                    "INSERT INTO quota_expense (house, mandate_id, holder_label, year, month, supplier_id, "
                    "net_brl, source_file, source_row_hash) "
                    "VALUES ('camara', :m, 'ZZTEST GRAPH DEPUTADA', 2100, :mo, :s, 10.00, 'TEST-v2-graph', :h)"
                ),
                {"m": m_dep, "mo": quota_month, "s": world["suppliers"]["shared"],
                 "h": _row_hash(f"young-q-{quota_month}")},
            )


@pytest.mark.parametrize(
    ("amendment_month", "quota_month", "expected_latest"),
    [
        (5, None, 2099),   # newest year only reaches May: fall back to the previous year
        (6, None, 2099),   # reaches June (data month 6, 5 complete months): falls back to the previous year
        (7, None, 2100),   # reaches July (data month 7, 6 complete months): newest year counts
        (3, 6, 2099),      # both sources young
        (3, 7, 2100),      # the quota month alone reaches the threshold: data month is the max of both
        (None, 6, 2099),   # quota-only month 6 falls back
        (None, 7, 2100),   # quota-only newest year reaches month 7
    ],
)
def test_window_anchor_uses_the_newest_year_only_from_month_seven(
    v2_graph_env, amendment_month, quota_month, expected_latest
):
    engine, _driver, bb_id = v2_graph_env
    world = _seed_v2_graph_scenario(engine, bb_id)
    _seed_prior_year_rows(engine, world)
    _add_young_year(engine, world, amendment_month=amendment_month, quota_month=quota_month)

    with engine.connect() as conn:
        one = graph_window_years(conn, _windowed("full", 1), scope=SENTINEL_SCOPE)
        two = graph_window_years(conn, _windowed("full", 2), scope=SENTINEL_SCOPE)
    assert one == (expected_latest,)
    assert two == ((2099, 2100) if expected_latest == 2100 else (2098, 2099))

    proj = _project(engine, _windowed("full", 1))
    assert proj.window_years == (expected_latest,)
    assert proj.stats()["window_years"] == [expected_latest]
    # The facts of the year left out of the window never reach the graph.
    all_years = {y for e in proj.amendment_edges for y in e.years} | {y for e in proj.quota_edges for y in e.years}
    assert all_years == {expected_latest}
