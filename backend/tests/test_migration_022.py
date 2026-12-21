"""Migration 022: the materialised view `indicator_dirigente_comum` ("Sócio ou dirigente comum a entidades pagas
pelo mesmo parlamentar", the red-flag #1 pilot of 2026-11-20, ADR-031). Real PostgreSQL; the sentinel world of
tests/indicator_world.py (the `dc_*` suppliers, their QSA rows in PARTNERS and the convênio of `dep_dc`) is
asserted on exact rows, never on real data.

The rule: a natural person of the QSA (normalised name + the Receita's masked document) is in the QSA of at least
two CNPJ roots that the same parliamentarian paid; the pairs collapse into groups (parliamentarian + set of
entities); a group is left out when every root is tied to another by name stem or by a common legal-entity partner
(R1, same group) or when one entity is a federated or philanthropic network anchor by name (R2); it is listed when
at least one shared person entered every entity's QSA on or before the month of the parliamentarian's first payment
to it (timeline gate)."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

SENTINEL_SUPPLIERS = "SELECT id FROM supplier WHERE cnpj LIKE '999%' OR natural_key LIKE '%ZZTEST%'"


async def _all(sql: str, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


async def _rows() -> dict[str, dict]:
    rows = await _all(f"SELECT * FROM indicator_dirigente_comum WHERE supplier_id IN ({SENTINEL_SUPPLIERS})")
    return {r["row_key"]: dict(r) for r in rows}


def _key(iw, person: str, *suppliers: str) -> str:
    ids = sorted(iw.suppliers[s] for s in suppliers)
    return f"person_{iw.persons[person]}.suppliers_" + "_".join(str(i) for i in ids)


@pytest.mark.asyncio
async def test_the_view_is_a_materialised_view_with_a_unique_row_key_and_the_columns_of_the_indicator():
    kind = await _all("SELECT relkind::text AS k FROM pg_class WHERE relname = 'indicator_dirigente_comum'")
    assert [r["k"] for r in kind] == ["m"]
    assert await _all("SELECT 1 FROM pg_indexes WHERE indexname = 'uq_indicator_dirigente_comum_row_key'")
    cols = {r["c"] for r in await _all(
        "SELECT a.attname AS c FROM pg_attribute a WHERE a.attrelid = 'indicator_dirigente_comum'::regclass "
        "AND a.attnum > 0 AND NOT a.attisdropped")}
    assert {"row_key", "rank", "person_id", "supplier_id", "legal_nature_group", "legal_nature_groups",
            "supplier_uf", "author_uf", "party", "house", "years", "first_payment_month", "entity_count",
            "root_count", "partner_count", "total_brl", "share_pct", "payment_path", "entity_supplier_ids",
            "entity_paid_brl", "entity_share_pct", "entity_payment_paths", "entity_legal_nature_groups"} == cols


@pytest.mark.asyncio
async def test_lists_exactly_the_groups_that_survive_the_rules_and_the_timeline(iw):
    assert set(await _rows()) == {_key(iw, "dep", "dc_a", "dc_b"), _key(iw, "cross", "dc_cam", "dc_sen")}


@pytest.mark.asyncio
async def test_a_group_carries_the_money_the_concentration_and_the_payment_path_of_each_entity(iw):
    r = (await _rows())[_key(iw, "dep", "dc_a", "dc_b")]
    # the lead entity (most money from the parliamentarian) is the row's supplier
    assert (r["person_id"], r["supplier_id"]) == (iw.persons["dep"], iw.suppliers["dc_a"])
    assert (r["author_uf"], r["party"], r["house"]) == ("BA", "PX", "camara")
    assert (r["legal_nature_group"], list(r["legal_nature_groups"]), r["supplier_uf"]) == (
        "for_profit", ["for_profit"], "BA")
    assert (r["total_brl"], r["entity_count"], r["root_count"]) == (Decimal("180000.00"), 2, 2)
    assert (list(r["years"]), r["first_payment_month"]) == ([2099], date(2099, 3, 1))
    # entities ordered by the parliamentarian's money; dc_a also got R$ 30,000 from an unresolved author
    assert list(r["entity_supplier_ids"]) == [iw.suppliers["dc_a"], iw.suppliers["dc_b"]]
    assert list(r["entity_paid_brl"]) == [Decimal("120000.00"), Decimal("60000.00")]
    assert list(r["entity_share_pct"]) == [Decimal("80.0"), Decimal("100.0")]
    assert r["share_pct"] == Decimal("80.0")                  # the smallest share of the group
    # the deputy's convênio names dc_a; dc_b was paid without one
    assert list(r["entity_payment_paths"]) == ["convenio", "direto"] and r["payment_path"] == "misto"
    assert list(r["entity_legal_nature_groups"]) == ["for_profit", "for_profit"]


@pytest.mark.asyncio
async def test_partner_count_is_the_shared_people_who_pass_the_timeline_gate(iw):
    """UM (entered long before), DOIS (entered dc_b in the payment month) count; TRES (entered dc_b the month
    after) does not; the homonym of UM with another masked document is another person; a partner without a
    document is never matched."""
    r = (await _rows())[_key(iw, "dep", "dc_a", "dc_b")]
    assert r["partner_count"] == 2


@pytest.mark.asyncio
async def test_one_person_paying_through_both_houses_is_one_parliamentarian(iw):
    r = (await _rows())[_key(iw, "cross", "dc_cam", "dc_sen")]
    assert (r["supplier_id"], r["total_brl"], r["partner_count"]) == (
        iw.suppliers["dc_cam"], Decimal("70000.00"), 1)
    assert (r["house"], r["author_uf"], r["party"]) == ("senado", "ES", "PY")   # the person's latest mandate
    assert list(r["entity_share_pct"]) == [Decimal("100.0"), Decimal("100.0")]
    assert (list(r["entity_payment_paths"]), r["payment_path"]) == (["direto", "direto"], "direto")


@pytest.mark.asyncio
async def test_the_exclusion_rules_and_the_timeline_gate_leave_groups_out(iw):
    keys = set(await _rows())
    assert _key(iw, "dep", "dc_late1", "dc_late2") not in keys      # entered dc_late2 after the payment
    assert _key(iw, "dep", "dc_stem1", "dc_stem2") not in keys      # R1: same name stem (GAMA)
    assert _key(iw, "dep", "dc_corp1", "dc_corp2") not in keys      # R1: a common legal-entity partner
    assert _key(iw, "dep", "dc_apae", "dc_net") not in keys         # R2: an APAE in the set


@pytest.mark.asyncio
async def test_no_column_carries_a_partner_name_or_document(iw):
    blob = " ".join(r["j"] for r in await _all(
        f"SELECT row_to_json(i)::text AS j FROM indicator_dirigente_comum i WHERE supplier_id IN ({SENTINEL_SUPPLIERS})"))
    assert blob and "SOCIO" not in blob and "***" not in blob
    assert not any(f"99070{n}" in blob for n in range(1, 10))   # the six digits of the masked documents


@pytest.mark.asyncio
async def test_ranked_by_money_and_row_keys_are_unique(iw):
    ranked = sorted((await _rows()).values(), key=lambda r: r["rank"])
    assert [r["supplier_id"] for r in ranked] == [iw.suppliers["dc_a"], iw.suppliers["dc_cam"]]
    n = (await _all("SELECT count(*) AS n, count(DISTINCT row_key) AS k, count(DISTINCT rank) AS r "
                    "FROM indicator_dirigente_comum"))[0]
    assert n["n"] == n["k"] == n["r"]


@pytest.mark.asyncio
async def test_never_names_an_ineligible_supplier(iw):
    assert (await _all(
        "SELECT count(*) AS n FROM indicator_dirigente_comum i, unnest(i.entity_supplier_ids) u(sid) "
        "JOIN supplier s ON s.id = u.sid WHERE NOT supplier_graph_eligible(s.kind, s.cnpj)"))[0]["n"] == 0
