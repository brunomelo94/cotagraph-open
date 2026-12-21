"""v2 read model refresh (P3-1, ADR-022): prune fact-orphaned suppliers/authors, refresh the
migration-012 materialised views, reconcile supplier_totals with the facts, gate glued-digit names.
Real PostgreSQL; prunes are scoped to sentinel rows so a real load is never touched."""
from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.conftest import make_sentinel_author, unknown_author_id, unidentified_supplier_id

SENTINEL_SUPPLIERS = "cnpj:999%"
SENTINEL_CODES = "999%"
KEY = "TEST-read-model"


def _supplier(engine, cnpj: str, name: str) -> int:
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name) VALUES (:nk, 'company', :c, :n) RETURNING id"
        ), {"nk": f"cnpj:{cnpj}", "c": cnpj, "n": name}).scalar_one()


def _quota(engine, supplier_id: int, net: str, label: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO quota_expense (house, holder_label, year, supplier_id, net_brl, source_file, source_row_hash) "
            "VALUES ('camara', 'ZZTEST LIDERANCA', 2099, :s, :n, 'TEST-read-model', :h)"
        ), {"s": supplier_id, "n": Decimal(net), "h": hashlib.sha256(label.encode()).hexdigest()})


def _amendment(engine, author_id: int, supplier_id: int, value: str) -> int:
    with engine.begin() as conn:
        amendment_id = conn.execute(text(
            "INSERT INTO amendment (code, type, author_id, year) VALUES ('ZZTEST-RM-1', 'bancada', :a, 2099) RETURNING id"
        ), {"a": author_id}).scalar_one()
        conn.execute(text(
            "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, value_brl, "
            "source_file, source_row_hash) VALUES (:a, 'bancada', DATE '2099-03-01', :s, :v, 'TEST-read-model', :h)"
        ), {"a": amendment_id, "s": supplier_id, "v": Decimal(value),
            "h": hashlib.sha256(b"rm-payment").hexdigest()})
    return amendment_id


def _refresh(engine, **kwargs):
    from pipelines.v2_read_model import refresh_read_model
    return refresh_read_model(engine, partition_key=KEY, supplier_key_pattern=SENTINEL_SUPPLIERS,
                              author_code_pattern=SENTINEL_CODES, **kwargs)


def _exists(engine, table: str, row_id: int) -> bool:
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table} WHERE id = :i"), {"i": row_id}).scalar_one() == 1


def test_prune_removes_fact_orphans_and_is_idempotent(v2_engine):
    used_by_quota = _supplier(v2_engine, "99907001000100", "ZZTEST QUOTA LTDA")
    used_by_amendment = _supplier(v2_engine, "99907002000100", "ZZTEST EMENDA LTDA")
    orphan = _supplier(v2_engine, "99907003000100", "ZZTEST ORFA LTDA")
    author = make_sentinel_author(v2_engine, "9990701", kind="bancada", uf="BA")
    orphan_author = make_sentinel_author(v2_engine, "9990702")
    _quota(v2_engine, used_by_quota, "10.00", "rm-quota")
    _amendment(v2_engine, author, used_by_amendment, "100.00")

    first = _refresh(v2_engine)
    assert first.ok, first.error
    assert (first.stats["pruned_suppliers"], first.stats["pruned_authors"]) == (1, 1)
    assert not _exists(v2_engine, "supplier", orphan) and not _exists(v2_engine, "author", orphan_author)
    for kept in (used_by_quota, used_by_amendment):
        assert _exists(v2_engine, "supplier", kept)
    assert _exists(v2_engine, "author", author)

    second = _refresh(v2_engine)
    assert second.ok and (second.stats["pruned_suppliers"], second.stats["pruned_authors"]) == (0, 0)


def test_prune_never_removes_the_seeded_buckets(v2_engine):
    from pipelines.v2_read_model import refresh_read_model
    result = refresh_read_model(v2_engine, partition_key=KEY, supplier_key_pattern="unidentified",
                                author_code_pattern="S/I")
    assert result.ok and (result.stats["pruned_suppliers"], result.stats["pruned_authors"]) == (0, 0)
    assert unidentified_supplier_id(v2_engine) and unknown_author_id(v2_engine)


def test_refresh_reconciles_and_logs_the_partition(v2_engine):
    supplier = _supplier(v2_engine, "99907004000100", "ZZTEST RECONCILIA LTDA")
    _quota(v2_engine, supplier, "12.34", "rm-rec-1")
    _quota(v2_engine, supplier, "-2.34", "rm-rec-2")   # refund: signed total
    result = _refresh(v2_engine)
    assert result.ok, result.error
    assert result.source_rows == result.persisted_rows and result.source_sum == result.persisted_sum
    with v2_engine.connect() as conn:
        total = conn.execute(text("SELECT quota_brl, payer_count FROM supplier_totals WHERE supplier_id = :s"),
                             {"s": supplier}).one()
        logged = conn.execute(text(
            "SELECT status, source_rows, persisted_rows, stats FROM dataset_partition "
            "WHERE source = 'v2_read_model' AND partition_key = :k ORDER BY id DESC LIMIT 1"
        ), {"k": KEY}).one()
    assert tuple(total) == (Decimal("10.00"), 1)
    assert logged.status == "ok" and logged.source_rows == logged.persisted_rows
    assert {"pruned_suppliers", "pruned_authors", "glued_digit_names", "graph_eligible_suppliers",
            "person_current_mandates"} <= set(logged.stats)


def test_gate_keeps_glued_cnpjs_out_of_the_aggregate(v2_engine):
    supplier = _supplier(v2_engine, "99907005000100", "ZZTEST GLUED LTDA 99907005000100")
    _quota(v2_engine, supplier, "1.00", "rm-glued")
    result = _refresh(v2_engine)
    assert result.ok, result.error
    assert result.stats["glued_digit_names"] >= 1
    with v2_engine.connect() as conn:
        name = conn.execute(text("SELECT name FROM supplier_totals WHERE supplier_id = :s"), {"s": supplier}).scalar_one()
    assert name == "ZZTEST GLUED LTDA"


def test_refresh_fails_fast_when_another_refresh_runs(v2_engine):
    from pipelines.partition_load import LoadInProgressError, advisory_lock
    from pipelines.v2_read_model import LOCK_NAME
    with advisory_lock(v2_engine, LOCK_NAME):
        with pytest.raises(LoadInProgressError):
            _refresh(v2_engine)


def test_cleanup_leaves_zero_sentinel_rows_in_supplier_totals(v2_engine):
    from tests.conftest import cleanup_v2_sentinels
    supplier = _supplier(v2_engine, "99907006000100", "ZZTEST TEARDOWN LTDA")
    _quota(v2_engine, supplier, "5.00", "rm-teardown")
    result = _refresh(v2_engine)
    assert result.ok, result.error
    cleanup_v2_sentinels(v2_engine)
    with v2_engine.connect() as conn:
        leftover = conn.execute(text(
            "SELECT count(*) FROM supplier_totals WHERE natural_key LIKE '%ZZTEST%' "
            "OR (cnpj IS NOT NULL AND cnpj LIKE '999%')"
        )).scalar_one()
    assert leftover == 0


def test_reconcile_compares_full_seven_tuple(v2_engine):
    from pipelines.v2_read_model import _aggregate, _facts
    supplier = _supplier(v2_engine, "99907007000100", "ZZTEST TUPLA LTDA")
    author = make_sentinel_author(v2_engine, "9990707", kind="bancada", uf="BA")
    _quota(v2_engine, supplier, "25.00", "rm-tuple-q")
    _amendment(v2_engine, author, supplier, "75.00")
    result = _refresh(v2_engine)
    assert result.ok, result.error
    with v2_engine.connect() as conn:
        facts = _facts(conn)
        agg = _aggregate(conn)
    assert len(facts) == 7 and facts == agg


# --- indicator views (migration 016, ADR-024) --------------------------------------------------------------------

INDICATOR_CODES = ("sobreposicao", "autor_unico", "concentracao_autor", "concentracao_coletiva",
                   "cota_compartilhada", "fora_da_uf", "recorrencia", "inicio_recente", "dirigente_comum")


def _capture_world(engine) -> tuple[int, int]:
    """A sentinel deputy and a for-profit company paid R$ 600,000 by that deputy only (an autor_unico row)."""
    from tests.conftest import make_sentinel_mandate, make_sentinel_person
    person = make_sentinel_person(engine, "ZZTEST INDICADOR PESSOA")
    make_sentinel_mandate(engine, person, house="camara", member_id="9990710", legislature=99,
                          display_name="ZZTEST INDICADOR")
    author = make_sentinel_author(engine, "9990710", kind="deputy", person_id=person, house="camara")
    supplier = _supplier(engine, "99907010000100", "ZZTEST CAPTURADA LTDA")
    with engine.begin() as conn:
        conn.execute(text("UPDATE supplier SET legal_nature = 'Sociedade Empresária Limitada' WHERE id = :s"),
                     {"s": supplier})
    _amendment(engine, author, supplier, "600000.00")
    return person, supplier


def _indicator_rows(engine, supplier: int) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM indicator_autor_unico WHERE supplier_id = :s"),
                            {"s": supplier}).scalar_one()


def test_refresh_publishes_the_indicator_views_and_logs_their_row_counts(v2_engine):
    _person, supplier = _capture_world(v2_engine)
    result = _refresh(v2_engine)
    assert result.ok, result.error
    for code in INDICATOR_CODES:
        assert f"indicator_rows_{code}" in result.stats, code
    assert result.stats["indicator_refresh_ms"] >= 0
    with v2_engine.connect() as conn:
        counts = {code: conn.execute(text(f"SELECT count(*) FROM indicator_{code}")).scalar_one()
                  for code in INDICATOR_CODES}
        logged = conn.execute(text(
            "SELECT stats FROM dataset_partition WHERE source = 'v2_read_model' AND partition_key = :k "
            "ORDER BY id DESC LIMIT 1"), {"k": KEY}).scalar_one()
    assert {code: logged[f"indicator_rows_{code}"] for code in INDICATOR_CODES} == counts
    assert counts["autor_unico"] >= 1 and _indicator_rows(v2_engine, supplier) == 1


def _registry(engine, supplier: int, opening, nature: str = "Sociedade Empresária Limitada") -> None:
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO supplier_registry (supplier_id, cnpj_basico, legal_name, legal_nature, opening_date, "
            "snapshot, source_row_hash) VALUES (:s, '99907010', 'ZZTEST CAPTURADA LTDA', :n, :o, 'TEST-2099-10', "
            "repeat('b', 64))"), {"s": supplier, "n": nature, "o": opening})


def _recent_rows(engine, supplier: int) -> list:
    with engine.connect() as conn:
        return list(conn.execute(text(
            "SELECT opening_date, first_payment_month, days_to_first_payment, total_brl "
            "FROM indicator_inicio_recente WHERE supplier_id = :s"), {"s": supplier}))


def test_refresh_publishes_the_recent_supplier_indicator_from_the_registry_and_follows_the_facts(v2_engine):
    """Migration 019: an opening date 100 days before the payment is a row; a registry correction to 400 days
    makes it disappear at the next refresh; the payment month of `_amendment` is 2099-03."""
    from datetime import date
    _person, supplier = _capture_world(v2_engine)       # a R$ 600,000 amendment payment of month 2099-03
    _registry(v2_engine, supplier, date(2098, 11, 21))
    assert _refresh(v2_engine).ok
    assert _recent_rows(v2_engine, supplier) == [(date(2098, 11, 21), date(2099, 3, 1), 100, 600000)]
    with v2_engine.begin() as conn:
        conn.execute(text("UPDATE supplier_registry SET opening_date = DATE '2098-01-25' WHERE supplier_id = :s"),
                     {"s": supplier})
    assert _refresh(v2_engine).ok
    assert _recent_rows(v2_engine, supplier) == []


def _shared_partner_world(engine) -> tuple[int, int, int]:
    """`_capture_world` plus a second company of another CNPJ root paid R$ 50,000 by the same deputy, and one QSA
    natural person (masked document) in both since 2090; registry names with distinct stems (rule R1)."""
    from datetime import date
    person, first = _capture_world(engine)              # R$ 600,000 in month 2099-03 through amendment ZZTEST-RM-1
    second = _supplier(engine, "99907011000100", "ZZTEST SEGUNDA LTDA")
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, value_brl, "
            "source_file, source_row_hash) SELECT ap.amendment_id, ap.type, ap.payment_month, :s, 50000, "
            "ap.source_file, repeat('c', 64) FROM amendment_payment ap WHERE ap.beneficiary_supplier_id = :f"
        ), {"s": second, "f": first})
        for i, (sid, name) in enumerate(((first, "ALFA OBRAS ZZTEST LTDA"), (second, "BRAVO EVENTOS ZZTEST LTDA"))):
            conn.execute(text(
                "INSERT INTO supplier_registry (supplier_id, cnpj_basico, legal_name, legal_nature, opening_date, "
                "snapshot, source_row_hash) VALUES (:s, :b, :n, 'Sociedade Empresária Limitada', DATE '2000-01-01', "
                "'TEST-2099-10', repeat(:h, 64))"), {"s": sid, "b": f"9990701{i}", "n": name, "h": "de"[i]})
            conn.execute(text(
                "INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, "
                "partner_document, entry_date, snapshot, source_row_hash) VALUES (:s, 'natural_person', "
                "'ZZTEST SOCIO', 'ZZTEST SOCIO', '***990710**', :e, 'TEST-2099-10', repeat(:h, 64))"
            ), {"s": sid, "e": date(2090, 1, 1), "h": "fg"[i]})
    return person, first, second


def _shared_rows(engine, person: int) -> list:
    with engine.connect() as conn:
        return list(conn.execute(text(
            "SELECT supplier_id, total_brl, partner_count, payment_path FROM indicator_dirigente_comum "
            "WHERE person_id = :p"), {"p": person}))


def test_refresh_publishes_the_shared_partner_indicator_from_the_qsa_and_follows_it(v2_engine):
    """Migration 022: one QSA member in two companies paid by the same deputy is a row; a QSA correction that
    moves the member's entry after the payment month makes it disappear at the next refresh."""
    person, first, _second = _shared_partner_world(v2_engine)
    assert _refresh(v2_engine).ok
    assert _shared_rows(v2_engine, person) == [(first, 650000, 1, "direto")]
    with v2_engine.begin() as conn:
        conn.execute(text("UPDATE supplier_partner SET entry_date = DATE '2099-04-01' WHERE partner_document = '***990710**' "
                          "AND supplier_id = :s"), {"s": first})
    assert _refresh(v2_engine).ok
    assert _shared_rows(v2_engine, person) == []


def test_refresh_replaces_indicator_rows_when_the_facts_change(v2_engine):
    _person, supplier = _capture_world(v2_engine)
    assert _refresh(v2_engine).ok and _indicator_rows(v2_engine, supplier) == 1
    with v2_engine.begin() as conn:
        conn.execute(text("UPDATE amendment_payment SET value_brl = 100.00 WHERE source_file = 'TEST-read-model'"))
    assert _refresh(v2_engine).ok
    assert _indicator_rows(v2_engine, supplier) == 0          # below the R$ 500,000 threshold now


def test_cleanup_leaves_no_stale_indicator_rows(v2_engine):
    from tests.conftest import cleanup_v2_sentinels, stale_indicator_views
    _person, supplier = _capture_world(v2_engine)
    assert _refresh(v2_engine).ok and _indicator_rows(v2_engine, supplier) == 1
    cleanup_v2_sentinels(v2_engine)
    with v2_engine.connect() as conn:
        assert stale_indicator_views(conn) == []
        assert conn.execute(text("SELECT count(*) FROM indicator_autor_unico WHERE supplier_id = :s"),
                            {"s": supplier}).scalar_one() == 0


@pytest.mark.parametrize("nature", [
    "Município", "Estado ou Distrito Federal", "União", "Autarquia Estadual ou do Distrito Federal",
    "Órgão Público do Poder Executivo Estadual ou do Distrito Federal", "Fundação Pública de Direito Público",
    "Fundo Público", "Consórcio Público de Direito Público (Associação Pública)",
    "Sociedade Empresária Limitada", "Associação Privada", "Fundação Privada", "Empresa Pública",
    "Sociedade de Economia Mista", "Cooperativa", "Organização Religiosa", "Serviço Social Autônomo",
])
def test_the_sql_public_group_is_the_loaders_public_entity_rule(v2_engine, nature):
    """supplier_dim.nature_kind (who is a public_entity) and the SQL legal_nature_group 'public' must agree."""
    from pipelines.supplier_dim import nature_kind
    with v2_engine.connect() as conn:
        group = conn.execute(text("SELECT legal_nature_group(:n)"), {"n": nature}).scalar_one()
    assert (group == "public") == (nature_kind(nature) == "public_entity")


def test_the_gate_counts_zero_ineligible_rows_with_an_individual_aggregate_in_the_world(v2_engine):
    """An individual aggregate paid R$ 9M by one deputy is never named, and the gate query sees none."""
    from pipelines.v2_read_model import _indicator_ineligible_rows
    from tests.conftest import make_sentinel_mandate, make_sentinel_person
    person = make_sentinel_person(v2_engine, "ZZTEST INDICADOR AGREGADO")
    make_sentinel_mandate(v2_engine, person, house="camara", member_id="9990711", legislature=99)
    author = make_sentinel_author(v2_engine, "9990711", kind="deputy", person_id=person, house="camara")
    with v2_engine.begin() as conn:
        aggregate = conn.execute(text(
            "INSERT INTO supplier (natural_key, kind, canonical_name) "
            "VALUES (:nk, 'individual_aggregate', 'PESSOAS FÍSICAS (AGREGADO)') RETURNING id"
        ), {"nk": f"individual:author:{author}"}).scalar_one()
    _amendment(v2_engine, author, aggregate, "9000000.00")
    assert _refresh(v2_engine).ok
    with v2_engine.connect() as conn:
        assert _indicator_ineligible_rows(conn) == 0
        assert conn.execute(text("SELECT count(*) FROM indicator_concentracao_autor WHERE person_id = :p"),
                            {"p": person}).scalar_one() == 0
