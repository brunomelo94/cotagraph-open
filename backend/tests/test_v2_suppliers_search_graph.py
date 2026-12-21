"""v2 supplier, search, graph, stats and meta contracts (ADR-014, ADR-022 CC-2/CC-3), on the v2
sentinel world and its v2 graph projection. Real PostgreSQL + Neo4j, no mocks."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.dependencies import get_neo4j
from app.main import app
from app.queries.graph import ExpandResponse, TopSpenders
from app.queries.search import SearchResponse
from app.queries.stats import StatsSummary
from app.queries.suppliers import SupplierPayerPage, SupplierProfile
from tests.conftest import _sync_db_url
from tests.v2_sentinels import CNPJ_GLUED, CNPJ_PUBLIC, CNPJ_SHARED

BANCO_DO_BRASIL = "00000000000191"


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- company / supplier profile ------------------------------------------------------------------------

async def test_company_profile_contract(v2_client, v2_world):
    profile = SupplierProfile.model_validate(await _get(v2_client, f"/api/v1/companies/{CNPJ_SHARED}"))
    assert (profile.supplier_id, profile.entity_id, profile.kind) == (
        v2_world.suppliers["shared"], f"beneficiary_{CNPJ_SHARED}", "company")
    assert (profile.amendment_brl, profile.quota_brl, profile.quota_camara_brl, profile.quota_senado_brl) == (
        1_500_000.0, 460.0, 260.0, 200.0)
    assert profile.ceap_brl == profile.quota_brl and profile.total_brl == 1_500_460.0
    assert (profile.payer_count, profile.is_shared, profile.graph_eligible, profile.in_graph) == (4, True, True, True)
    assert [(y.year, y.amendment_brl, y.quota_brl) for y in profile.by_year] == [(2099, 1_500_000.0, 460.0)]


async def test_company_name_never_carries_a_glued_cnpj(v2_client, v2_world):
    profile = SupplierProfile.model_validate(await _get(v2_client, f"/api/v1/companies/{CNPJ_GLUED}"))
    assert profile.name == "ZZTEST GLUED LTDA"


async def test_supplier_without_cnpj_and_ineligible_supplier(v2_client, v2_world):
    airline = SupplierProfile.model_validate(await _get(v2_client, f"/api/v1/suppliers/{v2_world.suppliers['airline']}"))
    assert (airline.cnpj, airline.entity_id, airline.kind) == (
        None, f"supplier_{v2_world.suppliers['airline']}", "airline_no_cnpj")
    assert (airline.quota_senado_brl, airline.in_graph, airline.graph_eligible) == (1234.56, True, True)
    indiv = SupplierProfile.model_validate(await _get(v2_client, f"/api/v1/suppliers/{v2_world.suppliers['indiv']}"))
    assert (indiv.kind, indiv.graph_eligible, indiv.in_graph) == ("individual_aggregate", False, False)


async def test_banco_do_brasil_is_never_in_the_graph(v2_client, v2_world):
    assert (await v2_client.get(f"/api/v1/graph/expand/beneficiary_{BANCO_DO_BRASIL}")).status_code == 404
    response = await v2_client.get(f"/api/v1/companies/{BANCO_DO_BRASIL}")
    if response.status_code == 404:
        pytest.skip("Banco do Brasil has no v2 money in this database")
    profile = SupplierProfile.model_validate(response.json())
    assert (profile.graph_eligible, profile.in_graph) == (False, False)


@pytest.mark.parametrize("path", ["/api/v1/companies/99999999999999", "/api/v1/companies/99999999999999/payers",
                                  "/api/v1/suppliers/2147483000", "/api/v1/suppliers/2147483000/payers"])
async def test_unknown_suppliers_404(v2_client, v2_world, path):
    assert (await v2_client.get(path)).status_code == 404


async def test_malformed_cnpj_is_rejected(v2_client):
    for bad in ("123", "1234567890123A", "123456789012345"):
        assert (await v2_client.get(f"/api/v1/companies/{bad}")).status_code == 422


async def test_company_profile_degrades_to_in_graph_null_on_neo4j_outage(v2_client, v2_world):
    """A Neo4j outage degrades one field, never the PostgreSQL-backed page (P1, 2026-08). The failure
    mode is simulated, not the database: every other in_graph test reads the real Neo4j."""
    class FailingNeo4jSession:
        async def run(self, *args, **kwargs):
            raise OSError("simulated Neo4j outage")

    async def failing_get_neo4j():
        yield FailingNeo4jSession()

    app.dependency_overrides[get_neo4j] = failing_get_neo4j
    try:
        response = await v2_client.get(f"/api/v1/companies/{CNPJ_SHARED}")
    finally:
        del app.dependency_overrides[get_neo4j]
    assert response.status_code == 200
    profile = SupplierProfile.model_validate(response.json())
    assert profile.in_graph is None and profile.total_brl > 0


# --- payers: same key as supplier_totals.payer_count -------------------------------------------------------

async def test_company_payers_contract(v2_client, v2_world):
    page = SupplierPayerPage.model_validate(await _get(v2_client, f"/api/v1/companies/{CNPJ_SHARED}/payers"))
    assert page.total == 4
    assert [(p.payer_type, p.name, p.amendment_brl, p.quota_brl, p.total_brl) for p in page.items] == [
        ("person", "ZZTEST DEPUTADA", 1_000_000.0, 250.0, 1_000_250.0),
        ("author", "ZZTEST AUTOR BANCADA", 500_000.0, 0.0, 500_000.0),
        ("person", "ZZTEST CRUZADO", 0.0, 200.0, 200.0),
        ("holder", "ZZTEST LIDERANCA", 0.0, 10.0, 10.0),
    ]
    dep, bancada, cross, holder = page.items
    assert (dep.entity_id, dep.camara_id, dep.role, dep.state) == (f"person_{v2_world.persons['dep']}", 9990601, "deputy", "BA")
    assert (bancada.entity_id, bancada.author_kind, bancada.uf) == (f"author_{v2_world.authors['bancada']}", "bancada", "BA")
    assert (cross.role, cross.quota_senado_brl, cross.ceap_brl) == ("senator", 200.0, 200.0)
    assert (holder.entity_id, holder.house) == (None, "camara")
    second = SupplierPayerPage.model_validate(await _get(v2_client, f"/api/v1/companies/{CNPJ_SHARED}/payers",
                                                         limit=2, offset=2))
    assert second.total == 4 and [p.name for p in second.items] == ["ZZTEST CRUZADO", "ZZTEST LIDERANCA"]


async def test_payer_count_parity_with_supplier_totals(v2_client, v2_world):
    """Sentinel suppliers plus the 15 largest real ones: the payers list counts what the profile counts."""
    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    with engine.connect() as conn:
        ids = [r[0] for r in conn.execute(text(
            "SELECT supplier_id FROM supplier_totals ORDER BY total_brl DESC, supplier_id LIMIT 15"))]
    engine.dispose()
    for supplier_id in set(ids) | set(v2_world.suppliers.values()):
        profile = await _get(v2_client, f"/api/v1/suppliers/{supplier_id}")
        payers = await _get(v2_client, f"/api/v1/suppliers/{supplier_id}/payers", limit=200)
        assert payers["total"] == profile["payer_count"], supplier_id
        assert round(sum(p["total_brl"] for p in payers["items"]), 2) == profile["total_brl"] or payers["total"] > 200


# --- search ------------------------------------------------------------------------------------------------

async def test_search_people_authors_and_suppliers(v2_client, v2_world):
    body = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest senador"))
    sen = next(i for i in body.items if i.id == str(v2_world.persons["sen"]))
    assert (sen.type, sen.entity_id, sen.subtitle, sen.total_brl) == (
        "person", f"person_{v2_world.persons['sen']}", "Senador(a) · NOVO / ES", 249_900.0 + 1234.56)
    unres = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest autor unres")).items
    assert [(i.type, i.subtitle) for i in unres] == [("author", "Autor pendente de identificação")]
    airline = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest linhas")).items
    assert [(i.type, i.entity_id, i.id) for i in airline] == [
        ("supplier", f"supplier_{v2_world.suppliers['airline']}", str(v2_world.suppliers["airline"]))]


async def test_search_cnpj_and_excluded_kinds(v2_client, v2_world):
    exact = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q=f" {CNPJ_PUBLIC} ")).items
    assert [(i.type, i.name, i.subtitle) for i in exact] == [("company", "ZZTEST MUNICIPIO DE TESTE", "2 pagador(es)")]
    masked = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="PESSOAS FÍSICAS (AGREGADO)", limit=50))
    assert str(v2_world.suppliers["indiv"]) not in {i.id for i in masked.items}
    assert (await _get(v2_client, "/api/v1/search", q="   "))["items"] == []


async def test_search_limit_splits_payers_and_suppliers(v2_client, v2_world):
    items = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest", limit=4)).items
    assert len(items) == 4
    kinds = [i.type for i in items]
    assert kinds[:2] == ["person", "author"] or {"person", "author"} >= set(kinds[:2])
    assert set(kinds[2:]) <= {"company", "supplier"}


async def test_search_requires_a_query(v2_client):
    assert (await v2_client.get("/api/v1/search")).status_code == 422


async def test_search_is_accent_insensitive_both_directions(v2_client, v2_world):
    """ADR-012's key: an accented query finds an unaccented name and vice versa."""
    accented = await _get(v2_client, "/api/v1/search", q="ZZTEST MUNICÍPIO")
    plain = await _get(v2_client, "/api/v1/search", q="zztest municipio")
    names = {i["name"] for i in accented["items"]}
    assert "ZZTEST MUNICIPIO DE TESTE" in names
    assert names == {i["name"] for i in plain["items"]}


async def test_search_escapes_like_wildcards(v2_client, v2_world):
    """F3: a literal `_` must not act as a SQL wildcard (unescaped it matches the space)."""
    body = await _get(v2_client, "/api/v1/search", q="zztest_compartilhada")
    assert not any("COMPARTILHADA" in i["name"].upper() for i in body["items"])


async def test_search_blank_query_echoes_the_query_with_no_results(v2_client, v2_world):
    """F4: whitespace-only must not degenerate into an unbounded browse."""
    body = await _get(v2_client, "/api/v1/search", q="   ")
    assert (body["query"], body["items"]) == ("   ", [])


# --- graph (v2 namespace) -------------------------------------------------------------------------------

async def _expand(client, entity_id, **params) -> ExpandResponse:
    return ExpandResponse.model_validate(await _get(client, f"/api/v1/graph/expand/{entity_id}", **params))


async def test_expand_person_and_deputy_alias(v2_client, v2_graph):
    pid = v2_graph.persons["dep"]
    person = await _expand(v2_client, f"person_{pid}")
    assert person.center == f"person_{pid}" and person.total_neighbours == 1 and not person.truncated
    center = person.nodes[0].data
    assert (center["type"], center["role"], center["camara_id"]) == ("person", "deputy", 9990601)
    assert person.nodes[1].data["id"] == f"beneficiary_{CNPJ_SHARED}" and person.nodes[1].data["type"] == "beneficiary"
    assert [(e.data["type"], e.data["value_brl"], e.data["edge_count"]) for e in person.edges] == [
        ("sent_amendment", 1_000_000.0, 1), ("paid_via_quota", 250.0, 2)]
    alias = await _expand(v2_client, "deputy_9990601")
    assert alias == person


async def test_expand_supplier_ranks_payers(v2_client, v2_graph):
    w = v2_graph
    full = await _expand(v2_client, f"beneficiary_{CNPJ_SHARED}")
    assert [n.data["id"] for n in full.nodes] == [
        f"beneficiary_{CNPJ_SHARED}", f"person_{w.persons['dep']}", f"author_{w.authors['bancada']}",
        f"person_{w.persons['cross']}"]
    assert all(e.data["target"] == f"beneficiary_{CNPJ_SHARED}" for e in full.edges)
    one = await _expand(v2_client, f"beneficiary_{CNPJ_SHARED}", limit=1)
    assert (one.truncated, one.total_neighbours, len(one.nodes)) == (True, 3, 2)


async def test_expand_edge_types_and_hub_suppression(v2_client, v2_graph):
    w = v2_graph
    quota = await _expand(v2_client, f"beneficiary_{CNPJ_SHARED}", edge_type="quota")
    ceap = await _expand(v2_client, f"beneficiary_{CNPJ_SHARED}", edge_type="ceap")
    assert quota == ceap and {e.data["type"] for e in quota.edges} == {"paid_via_quota"}
    assert {n.data["id"] for n in quota.nodes[1:]} == {f"person_{w.persons['dep']}", f"person_{w.persons['cross']}"}
    amendment = await _expand(v2_client, f"beneficiary_{CNPJ_SHARED}", edge_type="amendment")
    assert {n.data["id"] for n in amendment.nodes[1:]} == {f"person_{w.persons['dep']}", f"author_{w.authors['bancada']}"}
    hubless = await _expand(v2_client, f"person_{w.persons['cross']}", max_payers=3)
    assert {n.data["id"] for n in hubless.nodes[1:]} == {f"beneficiary_{CNPJ_GLUED}", f"beneficiary_{CNPJ_PUBLIC}"}


async def test_expand_authors_and_supplier_without_cnpj(v2_client, v2_graph):
    w = v2_graph
    bancada = await _expand(v2_client, f"author_{w.authors['bancada']}")
    assert bancada.center == f"author_{w.authors['bancada']}"
    assert (bancada.nodes[0].data["type"], bancada.nodes[0].data["pending_identification"]) == ("collective_author", False)
    person_author = await _expand(v2_client, f"author_{w.authors['dep']}")
    assert person_author.center == f"person_{w.persons['dep']}"
    airline = await _expand(v2_client, f"supplier_{w.suppliers['airline']}")
    assert airline.center == f"supplier_{w.suppliers['airline']}"
    assert [n.data["id"] for n in airline.nodes[1:]] == [f"person_{w.persons['sen']}"]
    edge = airline.edges[0].data
    assert (edge["houses"], edge["senado_brl"], edge["value_brl"]) == (["senado"], 1234.56, 1234.56)


@pytest.mark.parametrize("entity_id,status", [
    ("party_PT", 400), ("person_abc", 400), ("deputy_9990605", 404), ("person_2147483000", 404),
    ("supplier_2147483000", 404),
])
async def test_expand_errors(v2_client, v2_graph, entity_id, status):
    assert (await v2_client.get(f"/api/v1/graph/expand/{entity_id}")).status_code == status


async def test_expand_unresolved_author_not_projected(v2_client, v2_graph):
    # its only payment went to an individual aggregate, which never enters the graph (CC-2)
    assert (await v2_client.get(f"/api/v1/graph/expand/author_{v2_graph.authors['unres']}")).status_code == 404


async def test_top_spenders_one_year_from_postgres(v2_client, v2_graph):
    w = v2_graph
    people = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", year=2099))
    assert [(i.graph_id, i.total_brl, i.role) for i in people.items] == [
        (f"person_{w.persons['dep']}", 1_000_000.0, "deputy"),
        (f"person_{w.persons['sen']}", 249_900.0, "senator"),
        (f"person_{w.persons['cross']}", 95_000.0, "senator"),
    ]
    assert (people.items[1].state, people.items[1].camara_id) == ("ES", None)
    everyone = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", year=2099, scope="all"))
    assert [i.graph_id for i in everyone.items][:2] == [f"person_{w.persons['dep']}", f"author_{w.authors['bancada']}"]
    assert everyone.items[1].node_type == "collective_author" and everyone.items[1].kind == "bancada"
    empty = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", year=2000))
    assert empty.items == []


async def test_top_spenders_one_year_counts_only_pairs_the_graph_holds(v2_client, v2_graph):
    """A profile that leaves a pair out of the graph (free_tier: < R$ 1 M and not Especiais) leaves it
    out of the year view too, so a node's years add up to its all-years graph total (P3-5 m3)."""
    from neo4j import GraphDatabase

    from app.config import settings

    w = v2_graph
    cross, public = w.persons["cross"], w.suppliers["public"]
    drop = ("MATCH (:Person {person_id: $p})-[r:SENT_AMENDMENT]->(:Supplier {supplier_id: $s}) "
            "WITH r, properties(r) AS props DELETE r RETURN props")
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    props = None
    try:
        with driver.session() as s:
            props = s.run(drop, p=cross, s=public).single()["props"]
            graph_total = {f"person_{r['pid']}": r["total"] for r in s.run(
                "MATCH (p:Person)-[r:SENT_AMENDMENT]->(:Supplier) WHERE p.person_id IN $ids "
                "RETURN p.person_id AS pid, sum(r.value_brl) AS total", ids=list(w.persons.values()))}
        year = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", year=2099, limit=50))
        by_year = {i.graph_id: i.total_brl for i in year.items}
        assert by_year[f"person_{cross}"] == 75_000.0      # the R$ 20,000 finalidade pair is not in the graph
        assert by_year == graph_total                      # years add up to the all-years graph total
    finally:
        if props is not None:
            with driver.session() as s:
                s.run("MATCH (p:Person {person_id: $p}), (x:Supplier {supplier_id: $s}) "
                      "CREATE (p)-[r:SENT_AMENDMENT]->(x) SET r = $props", p=cross, s=public, props=props).consume()
        driver.close()


async def test_top_spenders_all_years_reads_the_v2_graph(v2_client, v2_graph):
    people = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", limit=50))
    assert people.items and all(i.node_type == "person" and i.graph_id.startswith("person_") for i in people.items)
    totals = [i.total_brl for i in people.items]
    assert totals == sorted(totals, reverse=True)
    everyone = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", scope="all", limit=50))
    assert everyone.items[0].total_brl >= people.items[0].total_brl


# --- stats / meta --------------------------------------------------------------------------------------

async def test_stats_summary_contract(v2_client, v2_world):
    summary = StatsSummary.model_validate(await _get(v2_client, "/api/v1/stats/summary"))
    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    with engine.connect() as conn:
        facts = conn.execute(text(
            "SELECT (SELECT coalesce(sum(value_brl), 0) FROM amendment_payment) AS a, "
            "(SELECT coalesce(sum(net_brl), 0) FROM quota_expense) AS q, "
            "(SELECT count(*) FROM person_current_mandate) AS people"
        )).one()
    engine.dispose()
    assert summary.total_amendments_brl == float(facts.a) and summary.total_quota_brl == float(facts.q)
    assert summary.total_ceap_brl == summary.total_quota_brl
    assert round(summary.quota_camara_brl + summary.quota_senado_brl, 2) == summary.total_quota_brl
    assert summary.total_people == facts.people == summary.total_deputies + summary.total_senators
    assert summary.latest_amendment_year == 2099
    legacy_keys = {"total_deputies", "total_beneficiaries", "total_amendments_brl", "latest_amendment_year",
                   "last_sync_at", "total_ceap_brl"}
    assert legacy_keys <= set(summary.model_dump())


async def test_meta_data_profile_endpoint(v2_client, v2_world):
    body = await _get(v2_client, "/api/v1/meta/data-profile")
    assert {"bancada", "finalidade_definida", "transferencia_especial"} <= set(body["amendment_types"])
    assert 2099 in body["amendment_years"]
    assert {"profile", "profiles", "amendment_periods", "quota_periods", "sources", "graph_profile",
            "graph_window_years"} <= set(body)
    window = body["graph_window_years"]
    assert window is None or (isinstance(window, list) and all(isinstance(y, int) for y in window))
