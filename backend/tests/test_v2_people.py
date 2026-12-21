"""v2 people, authors, amendments and quota contracts (ADR-021, ADR-022 CC-1/CC-3/CC-5), on the v2
sentinel world (tests/v2_sentinels.py). Real PostgreSQL, no mocks."""
import pytest

from app.queries.amendments import AmendmentPage
from app.queries.authors import AuthorDetail
from app.queries.people import PersonDetail, PersonPage
from app.queries.quota import QuotaBreakdown


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- Parlamentares list (CC-1) ---------------------------------------------------------------------

async def test_people_list_contract_and_senator_role_uf(v2_client, v2_world):
    body = await _get(v2_client, "/api/v1/people", house="senado", uf="ES")
    page = PersonPage.model_validate(body)
    by_id = {p.person_id: p for p in page.items}
    sen = by_id[v2_world.persons["sen"]]
    cross = by_id[v2_world.persons["cross"]]
    # role, party and UF come from the current mandate: the senator's latest Senado mandate
    assert (sen.role, sen.house, sen.party, sen.uf, sen.camara_id) == ("senator", "senado", "NOVO", "ES", None)
    assert sen.entity_id == f"person_{sen.person_id}"
    # one person across houses: listed once, as senator, with both houses and the Câmara id
    assert (cross.role, cross.houses, cross.party, cross.camara_id) == ("senator", ["camara", "senado"], "PODE", 9990603)
    assert all(p.house == "senado" and p.uf == "ES" for p in page.items)
    assert page.total == len(page.items) or page.total > len(page.items)
    # ordered by name in the database collation (en_US: "Marcos do Val" < "Marcos Guerra"; Python's
    # byte order disagrees), then id — compare with Postgres's own ORDER BY, not sorted()
    from sqlalchemy import text

    from app.dependencies import async_session
    async with async_session() as s:
        expected = (await s.execute(text(
            "SELECT person_id FROM person_current_mandate WHERE house = 'senado' AND uf = 'ES' "
            "ORDER BY display_name, person_id LIMIT :n"), {"n": len(page.items)})).scalars().all()
    assert [p.person_id for p in page.items] == expected


async def test_people_list_money_and_filters(v2_client, v2_world):
    page = PersonPage.model_validate(await _get(v2_client, "/api/v1/people", party="PT", uf="BA", limit=200))
    dep = next(p for p in page.items if p.person_id == v2_world.persons["dep"])
    assert (dep.role, dep.total_amendments_brl, dep.total_quota_brl, dep.camara_id) == ("deputy", 1_000_000.0, 250.0, 9990601)
    assert all(p.party == "PT" and p.uf == "BA" for p in page.items)


async def test_unresolved_and_collective_authors_are_never_people(v2_client, v2_world):
    body = await _get(v2_client, "/api/v1/search", q="ZZTEST AUTOR")
    types = {i["name"]: i["type"] for i in body["items"]}
    assert types["ZZTEST AUTOR UNRES"] == "author" and types["ZZTEST AUTOR BANCADA"] == "author"
    assert all(i["type"] != "person" for i in body["items"])


# --- person detail and compatibility URLs (ADR-022 §5) -------------------------------------------------

async def test_person_detail_contract(v2_client, v2_world):
    person = PersonDetail.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['cross']}"))
    assert (person.role, person.house, person.party, person.uf, person.state) == ("senator", "senado", "PODE", "ES", "ES")
    assert [(m.house, m.party, m.uf) for m in person.mandates] == [("senado", "PODE", "ES"), ("camara", "PSDB", "SP")]
    assert sorted((a.kind, a.house) for a in person.authors) == [("deputy", "camara"), ("senator", "senado")]
    stats = person.stats
    assert (stats.total_amendments_brl, stats.amendment_count, stats.amendment_payment_count) == (95_000.0, 2, 2)
    assert (stats.total_quota_brl, stats.quota_camara_brl, stats.quota_senado_brl) == (299.99, 0.0, 299.99)
    assert stats.total_ceap_brl == stats.total_quota_brl and stats.total_brl == 95_299.99


async def test_camara_compatibility_url_resolves_to_the_person(v2_client, v2_world):
    dep = await _get(v2_client, "/api/v1/deputies/9990601")
    assert dep["person_id"] == v2_world.persons["dep"]
    # the pre-v2 deputy detail keys are still there
    assert {"camara_id", "name", "party", "state", "photo_url"} <= set(dep)
    assert {"total_amendments_brl", "amendment_count", "total_ceap_brl"} <= set(dep["stats"])
    assert (dep["camara_id"], dep["role"], dep["party"], dep["state"]) == (9990601, "deputy", "PT", "BA")
    # a former deputy now in the Senado: same URL, shown as senator with the Senado mandate's UF
    cross = await _get(v2_client, "/api/v1/deputies/9990603")
    assert (cross["person_id"], cross["role"], cross["state"]) == (v2_world.persons["cross"], "senator", "ES")


async def test_siop_space_deputy_id_resolves_through_the_author_code(v2_client, v2_world):
    sen = await _get(v2_client, "/api/v1/deputies/9990602")
    assert (sen["person_id"], sen["role"], sen["camara_id"]) == (v2_world.persons["sen"], "senator", None)


@pytest.mark.parametrize("path", [
    "/api/v1/deputies/99999999",
    "/api/v1/deputies/9990605",          # the unresolved author's code: never a person (CC-5)
    "/api/v1/deputies/99999999/amendments",
    "/api/v1/deputies/99999999/ceap",
    "/api/v1/people/2147483000",
    "/api/v1/people/2147483000/amendments",
    "/api/v1/people/2147483000/quota",
    "/api/v1/authors/2147483000",
])
async def test_unknown_entities_404(v2_client, v2_world, path):
    assert (await v2_client.get(path)).status_code == 404


# --- amendments: types, years, refunds, cross-house ----------------------------------------------------

async def test_cross_house_person_amendments_cover_both_authors(v2_client, v2_world):
    page = AmendmentPage.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['cross']}/amendments"))
    assert (page.total, page.total_brl) == (2, 95_000.0)
    assert [(i.amount_brl, i.author_kind, i.house, i.type) for i in page.items] == [
        (75_000.0, "senator", "senado", "transferencia_especial"),
        (20_000.0, "deputy", "camara", "finalidade_definida"),
    ]
    first = page.items[0]
    assert first.beneficiary_name == "ZZTEST GLUED LTDA" and first.beneficiary_entity_id.startswith("beneficiary_")
    assert first.amendment_type == "Emenda Individual - Transferências Especiais" and first.year == 2099
    assert {t.type: t.total_brl for t in page.by_type} == {"finalidade_definida": 20_000.0, "transferencia_especial": 75_000.0}
    assert [(y.year, y.total_brl, y.payment_count) for y in page.by_year] == [(2099, 95_000.0, 2)]


async def test_amendment_type_and_year_filters(v2_client, v2_world):
    path = f"/api/v1/people/{v2_world.persons['cross']}/amendments"
    only_type = AmendmentPage.model_validate(await _get(v2_client, path, type="finalidade_definida"))
    assert [(i.amount_brl, i.type) for i in only_type.items] == [(20_000.0, "finalidade_definida")]
    other_year = AmendmentPage.model_validate(await _get(v2_client, path, year=2098))
    assert (other_year.total, other_year.items, other_year.by_year) == (0, [], [])
    assert (await v2_client.get(path, params={"type": "pix"})).status_code == 422


async def test_estorno_nets_inside_the_amendment_row(v2_client, v2_world):
    page = AmendmentPage.model_validate(await _get(v2_client, "/api/v1/deputies/9990602/amendments"))
    assert [(i.amount_brl, i.payment_count, i.beneficiary_kind) for i in page.items] == [(249_900.0, 2, "public_entity")]


async def test_amendment_pagination_is_deterministic(v2_client, v2_world):
    path = f"/api/v1/people/{v2_world.persons['cross']}/amendments"
    first = await _get(v2_client, path, limit=1)
    second = await _get(v2_client, path, limit=1, offset=1)
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["amount_brl"] == 75_000.0 and second["items"][0]["amount_brl"] == 20_000.0


# --- quota (CC-3): one líquido total with house breakdown, refunds included ------------------------------

async def test_person_quota_nets_refunds(v2_client, v2_world):
    quota = QuotaBreakdown.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['dep']}/quota"))
    assert (quota.total_brl, quota.quota_camara_brl, quota.quota_senado_brl) == (250.0, 250.0, 0.0)
    assert [(h.house, h.total_brl, h.count) for h in quota.by_house] == [("camara", 250.0, 2)]
    assert [(s.name, s.total_brl, s.count, s.kind) for s in quota.top_suppliers] == [
        ("ZZTEST COMPARTILHADA LTDA", 250.0, 2, "company")
    ]
    compat_path = QuotaBreakdown.model_validate(await _get(v2_client, "/api/v1/deputies/9990601/ceap"))
    assert compat_path == quota


async def test_senate_quota_and_year_filter(v2_client, v2_world):
    path = f"/api/v1/people/{v2_world.persons['cross']}/quota"
    quota = QuotaBreakdown.model_validate(await _get(v2_client, path))
    assert (quota.total_brl, quota.quota_senado_brl) == (299.99, 299.99)
    assert {s.name for s in quota.top_suppliers} == {"ZZTEST COMPARTILHADA LTDA", "ZZTEST GLUED LTDA"}
    empty = QuotaBreakdown.model_validate(await _get(v2_client, path, year=2098))
    assert (empty.total_brl, empty.by_house, empty.top_suppliers) == (0.0, [], [])


# --- authors (CC-5) ------------------------------------------------------------------------------------

async def test_unresolved_author_page(v2_client, v2_world):
    author = AuthorDetail.model_validate(await _get(v2_client, f"/api/v1/authors/{v2_world.authors['unres']}"))
    assert (author.kind, author.pending_identification, author.person_id, author.person_entity_id) == (
        "person_unresolved", True, None, None)
    assert (author.siop_code, author.stats.total_amendments_brl, author.stats.amendment_count) == ("9990605", 10_000.0, 1)


async def test_collective_author_page_has_no_warning(v2_client, v2_world):
    author = AuthorDetail.model_validate(await _get(v2_client, f"/api/v1/authors/{v2_world.authors['bancada']}"))
    assert (author.kind, author.pending_identification, author.uf, author.stats.total_amendments_brl) == (
        "bancada", False, "BA", 500_000.0)
    page = AmendmentPage.model_validate(await _get(v2_client, f"/api/v1/authors/{v2_world.authors['bancada']}/amendments"))
    assert [(i.amount_brl, i.type, i.author_kind) for i in page.items] == [(500_000.0, "bancada", "bancada")]


async def test_person_author_points_at_the_person(v2_client, v2_world):
    author = AuthorDetail.model_validate(await _get(v2_client, f"/api/v1/authors/{v2_world.authors['dep']}"))
    assert author.person_entity_id == f"person_{v2_world.persons['dep']}" and not author.pending_identification
