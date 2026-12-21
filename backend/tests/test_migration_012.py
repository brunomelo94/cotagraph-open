"""Migration 012 (data foundation v2 read model, P3-1): mandate of an amendment (ADR-021 §2),
supplier_totals, person_current_mandate, supplier display-name gate, graph eligibility (ADR-022 CC-2)
and the new indexes. Real PostgreSQL, sentinel scenario from tests/v2_sentinels.py."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.v2_sentinels import CNPJ_GLUED, CNPJ_SHARED


async def _all(sql: str, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


async def _mandate(person_id: int, house: str, year: int):
    rows = await _all(
        "SELECT mandate_id, covered FROM mandate_for_amendment(:p, :h, :y)", p=person_id, h=house, y=year
    )
    assert len(rows) <= 1
    return (rows[0]["mandate_id"], rows[0]["covered"]) if rows else None


# --- objects -------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_read_model_objects_exist():
    rows = await _all(
        "SELECT c.relname, c.relkind::text AS relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = ANY(:names)",
        names=["supplier_totals", "person_current_mandate", "amendment_mandate"],
    )
    assert {r["relname"]: r["relkind"] for r in rows} == {
        "supplier_totals": "m", "person_current_mandate": "m", "amendment_mandate": "v",
    }
    functions = {r["proname"] for r in await _all(
        "SELECT proname FROM pg_proc WHERE proname = ANY(:n)",
        n=["mandate_for_amendment", "amendment_proposal_date", "supplier_display_name", "supplier_graph_eligible"],
    )}
    assert functions == {"mandate_for_amendment", "amendment_proposal_date", "supplier_display_name",
                         "supplier_graph_eligible"}


@pytest.mark.asyncio
async def test_new_indexes_exist():
    names = {
        "idx_amendment_payment_indicated_by",
        "uq_supplier_totals_supplier", "uq_supplier_totals_cnpj", "idx_supplier_totals_total",
        "idx_supplier_totals_payers", "idx_supplier_totals_name_unaccent_trgm",
        "uq_person_current_mandate_person", "idx_person_current_mandate_filters",
        "idx_person_current_mandate_name_unaccent_trgm",
    }
    found = {r["indexname"] for r in await _all("SELECT indexname FROM pg_indexes WHERE indexname = ANY(:n)",
                                                n=list(names))}
    assert found == names


# --- mandate of an amendment (ADR-021 §2) ----------------------------------------------------

@pytest.mark.asyncio
async def test_proposal_date_is_first_of_november_of_the_year_before():
    rows = await _all("SELECT amendment_proposal_date(2023) AS d")
    assert rows[0]["d"] == date(2022, 11, 1)


@pytest.mark.asyncio
async def test_deputy_mandate_follows_the_proposal_date(v2_world):
    dep, m = v2_world.persons["dep"], v2_world.mandates
    assert await _mandate(dep, "camara", 2095) == (m["dep_old"], True)   # filed 2094-11-01
    assert await _mandate(dep, "camara", 2096) == (m["dep_new"], True)   # filed 2095-11-01
    assert await _mandate(dep, "camara", 2099) == (m["dep_new"], True)   # filed 2098-11-01, ends 2099-01-31
    assert await _mandate(dep, "camara", 2110) == (m["dep_new"], False)  # nearest, after every mandate
    assert await _mandate(dep, "camara", 2080) == (m["dep_old"], False)  # nearest, before every mandate
    assert await _mandate(dep, "senado", 2099) is None                    # no mandate in that house


@pytest.mark.asyncio
async def test_senator_overlapping_mandates_pick_the_latest_start(v2_world):
    sen, m = v2_world.persons["sen"], v2_world.mandates
    assert await _mandate(sen, "senado", 2099) == (m["sen_late"], True)
    assert await _mandate(sen, "senado", 2097) == (m["sen"], True)


@pytest.mark.asyncio
async def test_cross_house_person_uses_the_author_house(v2_world):
    cross, m = v2_world.persons["cross"], v2_world.mandates
    assert await _mandate(cross, "camara", 2095) == (m["cross_cam"], True)
    assert await _mandate(cross, "senado", 2095) == (m["cross_sen"], False)  # starts 2095-02-01
    assert await _mandate(cross, "senado", 2099) == (m["cross_sen"], True)
    assert await _mandate(cross, "camara", 2099) == (m["cross_cam"], False)


@pytest.mark.asyncio
async def test_amendment_mandate_view(v2_world):
    rows = await _all(
        "SELECT amendment_id, author_kind, person_id, house, mandate_id, covered FROM amendment_mandate "
        "WHERE amendment_id = ANY(:ids)", ids=list(v2_world.amendments.values()),
    )
    got = {r["amendment_id"]: (r["author_kind"], r["person_id"], r["house"], r["mandate_id"], r["covered"])
           for r in rows}
    a, p, m = v2_world.amendments, v2_world.persons, v2_world.mandates
    assert got == {
        a["am_dep"]: ("deputy", p["dep"], "camara", m["dep_new"], True),
        a["am_sen"]: ("senator", p["sen"], "senado", m["sen_late"], True),
        a["am_cross_sen"]: ("senator", p["cross"], "senado", m["cross_sen"], True),
        a["am_cross_cam"]: ("deputy", p["cross"], "camara", m["cross_cam"], False),
        a["am_unres"]: ("person_unresolved", None, None, None, None),   # never shown as a person
        a["am_bancada"]: ("bancada", None, None, None, None),
    }


# --- current mandate projection --------------------------------------------------------------

@pytest.mark.asyncio
async def test_person_current_mandate(v2_world):
    rows = await _all(
        "SELECT person_id, mandate_id, house, party, uf, display_name, houses FROM person_current_mandate "
        "WHERE person_id = ANY(:ids)", ids=list(v2_world.persons.values()),
    )
    got = {r["person_id"]: (r["mandate_id"], r["house"], r["party"], r["uf"], r["display_name"], r["houses"])
           for r in rows}
    p, m = v2_world.persons, v2_world.mandates
    assert got == {
        p["dep"]: (m["dep_new"], "camara", "PT", "BA", "ZZTEST DEPUTADA", ["camara"]),
        p["sen"]: (m["sen_late"], "senado", "NOVO", "ES", "ZZTEST SENADOR", ["senado"]),
        p["cross"]: (m["cross_sen"], "senado", "PODE", "ES", "ZZTEST CRUZADO", ["camara", "senado"]),
    }


@pytest.mark.asyncio
async def test_person_current_mandate_has_one_row_per_person_with_a_mandate():
    rows = await _all(
        "SELECT (SELECT count(*) FROM person_current_mandate) AS projected, "
        "(SELECT count(DISTINCT person_id) FROM mandate) AS persons"
    )
    assert rows[0]["projected"] == rows[0]["persons"]


# --- supplier_totals -------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_supplier_totals_sentinel_values(v2_world):
    rows = await _all("SELECT * FROM supplier_totals WHERE supplier_id = ANY(:ids)",
                      ids=list(v2_world.suppliers.values()))
    by_key = {k: next(r for r in rows if r["supplier_id"] == sid) for k, sid in v2_world.suppliers.items()}

    shared = by_key["shared"]
    assert shared["cnpj"] == CNPJ_SHARED and shared["kind"] == "company"
    assert shared["name"] == "ZZTEST COMPARTILHADA LTDA"
    assert (shared["amendment_brl"], shared["quota_brl"], shared["total_brl"]) == (
        Decimal("1500000.00"), Decimal("460.00"), Decimal("1500460.00"))
    assert (shared["quota_camara_brl"], shared["quota_senado_brl"]) == (Decimal("260.00"), Decimal("200.00"))
    assert (shared["amendment_payment_count"], shared["quota_expense_count"]) == (2, 4)
    # payers: person dep (amendment + quota = 1), bancada author, person cross, leadership holder
    assert (shared["payer_count"], shared["amendment_payer_count"], shared["quota_payer_count"]) == (4, 2, 3)
    assert shared["is_shared"] is True and shared["graph_eligible"] is True
    assert shared["amendment_types"] == ["bancada", "finalidade_definida"]
    assert shared["amendment_years"] == [2099] and shared["quota_years"] == [2099]
    assert (shared["first_payment_month"], shared["last_payment_month"]) == (date(2099, 3, 1), date(2099, 4, 1))

    public = by_key["public"]
    assert public["kind"] == "public_entity"
    assert (public["amendment_brl"], public["quota_brl"]) == (Decimal("269900.00"), Decimal("0.00"))  # estorno
    assert public["amendment_types"] == ["finalidade_definida", "transferencia_especial"]
    assert public["quota_years"] == [] and public["payer_count"] == 2
    assert (public["first_payment_month"], public["last_payment_month"]) == (date(2099, 5, 1), date(2099, 8, 1))

    airline = by_key["airline"]
    assert airline["cnpj"] is None and airline["kind"] == "airline_no_cnpj" and airline["graph_eligible"] is True
    assert (airline["amendment_brl"], airline["quota_senado_brl"]) == (Decimal("0.00"), Decimal("1234.56"))
    assert airline["amendment_types"] == [] and airline["is_shared"] is False
    assert airline["first_payment_month"] is None

    indiv = by_key["indiv"]
    assert indiv["graph_eligible"] is False and indiv["payer_count"] == 1

    glued = by_key["glued"]
    assert glued["cnpj"] == CNPJ_GLUED and glued["name"] == "ZZTEST GLUED LTDA"   # gate: no glued CNPJ
    # one person paid through a Senado amendment and Senado quota: one payer
    assert (glued["payer_count"], glued["amendment_payer_count"], glued["quota_payer_count"]) == (1, 1, 1)


@pytest.mark.asyncio
async def test_supplier_totals_reconcile_with_the_v2_facts(v2_world):
    """Fact reconciliation over the whole database (sentinels + any real load)."""
    rows = await _all("""
        SELECT (SELECT coalesce(sum(amendment_brl), 0) FROM supplier_totals) AS mv_amendment,
               (SELECT coalesce(sum(value_brl), 0) FROM amendment_payment) AS facts_amendment,
               (SELECT coalesce(sum(quota_brl), 0) FROM supplier_totals) AS mv_quota,
               (SELECT coalesce(sum(net_brl), 0) FROM quota_expense) AS facts_quota,
               (SELECT coalesce(sum(amendment_payment_count), 0) FROM supplier_totals) AS mv_payments,
               (SELECT count(*) FROM amendment_payment) AS facts_payments,
               (SELECT coalesce(sum(quota_expense_count), 0) FROM supplier_totals) AS mv_expenses,
               (SELECT count(*) FROM quota_expense) AS facts_expenses,
               (SELECT count(*) FROM supplier_totals) AS mv_suppliers,
               (SELECT count(*) FROM (SELECT beneficiary_supplier_id FROM amendment_payment
                                      UNION SELECT supplier_id FROM quota_expense) s) AS facts_suppliers
    """)
    r = rows[0]
    assert r["mv_amendment"] == r["facts_amendment"]
    assert r["mv_quota"] == r["facts_quota"]
    assert r["mv_payments"] == r["facts_payments"]
    assert r["mv_expenses"] == r["facts_expenses"]
    assert r["mv_suppliers"] == r["facts_suppliers"]

    mismatches = await _all("""
        WITH facts AS (
            SELECT supplier_id, sum(a) AS a, sum(q) AS q, sum(qc) AS qc, sum(qs) AS qs FROM (
                SELECT beneficiary_supplier_id AS supplier_id, value_brl AS a, 0 AS q, 0 AS qc, 0 AS qs
                FROM amendment_payment
                UNION ALL
                SELECT supplier_id, 0, net_brl, CASE WHEN house = 'camara' THEN net_brl ELSE 0 END,
                       CASE WHEN house = 'senado' THEN net_brl ELSE 0 END FROM quota_expense
            ) f GROUP BY supplier_id
        )
        SELECT f.supplier_id FROM facts f FULL JOIN supplier_totals t ON t.supplier_id = f.supplier_id
        WHERE t.supplier_id IS NULL OR f.supplier_id IS NULL OR t.amendment_brl <> f.a OR t.quota_brl <> f.q
           OR t.quota_camara_brl <> f.qc OR t.quota_senado_brl <> f.qs OR t.total_brl <> f.a + f.q
        LIMIT 5
    """)
    assert mismatches == []


@pytest.mark.asyncio
async def test_supplier_totals_names_never_carry_a_glued_cnpj(v2_world):
    rows = await _all(
        "SELECT supplier_id, name FROM supplier_totals WHERE name ~ '[0-9]{12,}' AND name IS DISTINCT FROM cnpj"
    )
    assert rows == []


@pytest.mark.asyncio
async def test_supplier_display_name():
    cases = {
        "COMERCIO DE COMBUSTIVEIS NOVA ALIANCA LTDA 0043951400030 MG": "COMERCIO DE COMBUSTIVEIS NOVA ALIANCA LTDA MG",
        "VIDA PLAZA LTDA ME CNPJ 19675650000165": "VIDA PLAZA LTDA ME",
        "VIDA PLAZA LTDA ME CNPJ: 19675650000165": "VIDA PLAZA LTDA ME",
        "EMPRESA X - CNPJ: 12345678000199": "EMPRESA X",
        "EMPRESA Y / 12345678000199": "EMPRESA Y",
        "JOÃO SEBASTIÃO TESTE 999000111222": "JOÃO SEBASTIÃO TESTE",
        "00530352000159": "00530352000159",       # the source gives no name: keep the CNPJ
        "3M DO BRASIL LTDA": "3M DO BRASIL LTDA",
        "LOJA 123456789 LTDA": "LOJA 123456789 LTDA",   # shorter numbers are kept
    }
    for raw, expected in cases.items():
        rows = await _all("SELECT supplier_display_name(:n) AS name", n=raw)
        assert rows[0]["name"] == expected, raw


@pytest.mark.asyncio
async def test_supplier_graph_eligibility_rule():
    """ADR-022 CC-2: named companies, public entities and named airlines without CNPJ; never Banco do
    Brasil (payment intermediary), the unidentified bucket or individual aggregates."""
    cases = [
        ("company", "99906001000100", True),
        ("public_entity", "99906002000100", True),
        ("airline_no_cnpj", None, True),
        ("public_entity", "00000000000191", False),
        ("unidentified", None, False),
        ("individual_aggregate", None, False),
    ]
    for kind, cnpj, expected in cases:
        rows = await _all("SELECT supplier_graph_eligible(:k, :c) AS ok", k=kind, c=cnpj)
        assert rows[0]["ok"] is expected, (kind, cnpj)


# --- index usability (EXPLAIN) -----------------------------------------------------------------

async def _plan(sql: str, **params) -> str:
    """EXPLAIN text with sequential scans disabled: proves the planner *can* use the index for
    this predicate even on a small test database (the PR records the real plans)."""
    from app.dependencies import async_session
    async with async_session() as s:
        await s.execute(text("SET LOCAL enable_seqscan = off"))
        rows = (await s.execute(text(f"EXPLAIN {sql}"), params)).scalars().all()
        await s.rollback()
    return "\n".join(rows)


@pytest.mark.asyncio
@pytest.mark.parametrize(("sql", "params", "index"), [
    ("SELECT id FROM amendment_payment WHERE indicated_by_person_id = :p", {"p": 1},
     "idx_amendment_payment_indicated_by"),
    ("SELECT * FROM supplier_totals WHERE cnpj = :c", {"c": CNPJ_SHARED}, "uq_supplier_totals_cnpj"),
    ("SELECT * FROM supplier_totals WHERE supplier_id = :s", {"s": 1}, "uq_supplier_totals_supplier"),
    ("SELECT supplier_id FROM supplier_totals ORDER BY total_brl DESC, supplier_id LIMIT 20", {},
     "idx_supplier_totals_total"),
    ("SELECT supplier_id FROM supplier_totals ORDER BY payer_count DESC, supplier_id LIMIT 20", {},
     "idx_supplier_totals_payers"),
    ("SELECT supplier_id FROM supplier_totals WHERE upper(immutable_unaccent(name)) LIKE upper(immutable_unaccent(:q))",
     {"q": "%compartilhada%"}, "idx_supplier_totals_name_unaccent_trgm"),
    ("SELECT person_id FROM person_current_mandate WHERE house = :h AND uf = :uf", {"h": "senado", "uf": "ES"},
     "idx_person_current_mandate_filters"),
    ("SELECT person_id FROM person_current_mandate "
     "WHERE upper(immutable_unaccent(display_name)) LIKE upper(immutable_unaccent(:q))", {"q": "%cruzado%"},
     "idx_person_current_mandate_name_unaccent_trgm"),
])
async def test_index_is_usable(sql, params, index):
    assert index in await _plan(sql, **params)
