"""Official photo URLs (ADR-025) on every person-shaped read, on the v2 sentinel world
(tests/v2_sentinels.py: `dep` has a Câmara photo, `sen` has none, `cross` has both a Câmara and a Senado
photo and a Senado current mandate). Real PostgreSQL + Neo4j, no mocks."""
from app.queries.graph import ExpandResponse, TopSpenders
from app.queries.people import PersonDetail, PersonPage
from app.queries.search import SearchResponse
from app.queries.suppliers import SupplierPayerPage
from tests.v2_sentinels import CNPJ_SHARED, PHOTO_CROSS_SENADO, PHOTO_DEP


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_person_detail_photo_url_prefers_the_house_of_the_current_mandate(v2_client, v2_world):
    dep = PersonDetail.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['dep']}"))
    sen = PersonDetail.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['sen']}"))
    cross = PersonDetail.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['cross']}"))
    assert dep.photo_url == PHOTO_DEP
    assert sen.photo_url is None                    # no photo in the source: the UI shows initials
    assert cross.photo_url == PHOTO_CROSS_SENADO    # current mandate is the Senado one, not the older Câmara one
    compat = await _get(v2_client, "/api/v1/deputies/9990601")
    assert compat["photo_url"] == PHOTO_DEP


async def test_people_list_and_deputies_list_carry_photo_url(v2_client, v2_world):
    page = PersonPage.model_validate(await _get(v2_client, "/api/v1/people", party="PT", uf="BA", limit=200))
    assert next(p for p in page.items if p.person_id == v2_world.persons["dep"]).photo_url == PHOTO_DEP
    senate = PersonPage.model_validate(await _get(v2_client, "/api/v1/people", house="senado", uf="ES", limit=200))
    by_id = {p.person_id: p.photo_url for p in senate.items}
    assert by_id[v2_world.persons["sen"]] is None
    assert by_id[v2_world.persons["cross"]] == PHOTO_CROSS_SENADO
    legacy_shape = await _get(v2_client, "/api/v1/deputies", party="PT", uf="BA", limit=200)
    assert any(i["photo_url"] == PHOTO_DEP for i in legacy_shape["items"])


async def test_search_company_payers_expand_and_top_spenders_carry_photo_url(v2_client, v2_graph):
    w = v2_graph
    found = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest deputada")).items
    person = next(i for i in found if i.type == "person")
    assert person.photo_url == PHOTO_DEP
    airline = SearchResponse.model_validate(await _get(v2_client, "/api/v1/search", q="zztest linhas")).items
    assert [i.photo_url for i in airline] == [None]  # only people have photos

    payers = SupplierPayerPage.model_validate(await _get(v2_client, f"/api/v1/companies/{CNPJ_SHARED}/payers"))
    by_name = {p.name: p for p in payers.items}
    assert by_name["ZZTEST DEPUTADA"].photo_url == PHOTO_DEP
    assert by_name["ZZTEST CRUZADO"].photo_url == PHOTO_CROSS_SENADO
    assert by_name["ZZTEST AUTOR BANCADA"].photo_url is None and by_name["ZZTEST LIDERANCA"].photo_url is None

    expanded = ExpandResponse.model_validate(await _get(v2_client, f"/api/v1/graph/expand/person_{w.persons['dep']}"))
    nodes = {n.data["id"]: n.data for n in expanded.nodes}
    assert nodes[f"person_{w.persons['dep']}"]["photo_url"] == PHOTO_DEP
    assert "photo_url" not in nodes[f"beneficiary_{CNPJ_SHARED}"]
    around_supplier = ExpandResponse.model_validate(await _get(v2_client, f"/api/v1/graph/expand/beneficiary_{CNPJ_SHARED}"))
    people = {n.data["id"]: n.data["photo_url"] for n in around_supplier.nodes if n.data["type"] == "person"}
    assert people[f"person_{w.persons['dep']}"] == PHOTO_DEP
    assert people[f"person_{w.persons['cross']}"] == PHOTO_CROSS_SENADO

    for kwargs in ({}, {"year": 2099}):  # the all-years (Neo4j) and one-year (PostgreSQL) rankings
        top = TopSpenders.model_validate(await _get(v2_client, "/api/v1/graph/top-spenders", limit=50, **kwargs))
        photos = {i.graph_id: i.photo_url for i in top.items}
        assert photos[f"person_{w.persons['dep']}"] == PHOTO_DEP
        assert photos[f"person_{w.persons['sen']}"] is None
    everyone = TopSpenders.model_validate(
        await _get(v2_client, "/api/v1/graph/top-spenders", year=2099, scope="all", limit=50))
    assert all(i.photo_url is None for i in everyone.items if i.node_type == "collective_author")
