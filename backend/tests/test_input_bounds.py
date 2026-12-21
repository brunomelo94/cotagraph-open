"""Out-of-range integers are client errors, never 500s (P3-3 review m1/n2), and `year=0` means
"all years" (the meaning the pre-v2 routes gave it). Real PostgreSQL/Neo4j, no mocks.

asyncpg binds ids as int4 and `make_date` overflows on huge years: without bounds those reached the
database and surfaced as 500 `DataError`s.
"""
import pytest

from app.queries.entity_ids import INT32_MAX, InvalidEntityId, parse_entity_id

HUGE = 99_999_999_999  # > int32, > year 9999


# --- entity id parser -----------------------------------------------------------------------------------

def test_entity_id_key_is_capped_at_int32():
    assert parse_entity_id(f"person_{INT32_MAX}").key == INT32_MAX
    assert parse_entity_id("deputy_1").key == 1
    for bad in (f"person_{INT32_MAX + 1}", f"deputy_{HUGE}", f"author_{HUGE}", f"supplier_{HUGE}", "person_0", "deputy_0", "person_-5"):
        with pytest.raises(InvalidEntityId):
            parse_entity_id(bad)


# --- v2 routes ------------------------------------------------------------------------------------------

V2_ID_PATHS = [
    "/api/v1/people/{id}",
    "/api/v1/people/{id}/amendments",
    "/api/v1/people/{id}/quota",
    "/api/v1/authors/{id}",
    "/api/v1/authors/{id}/amendments",
    "/api/v1/suppliers/{id}",
    "/api/v1/suppliers/{id}/payers",
]


@pytest.mark.parametrize("template", V2_ID_PATHS)
@pytest.mark.parametrize("bad_id", [HUGE, INT32_MAX + 1, 0, -1])
async def test_v2_out_of_range_ids_are_422(v2_client, template, bad_id):
    response = await v2_client.get(template.format(id=bad_id))
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("template", V2_ID_PATHS)
async def test_v2_in_range_unknown_ids_stay_404(v2_client, template):
    response = await v2_client.get(template.format(id=INT32_MAX))
    assert response.status_code == 404, response.text


@pytest.mark.parametrize("path", ["/api/v1/people/{id}/amendments", "/api/v1/people/{id}/quota"])
@pytest.mark.parametrize("year", [HUGE, 10_000, -1])
async def test_v2_out_of_range_year_is_422(v2_client, v2_world, path, year):
    response = await v2_client.get(path.format(id=v2_world.persons["dep"]), params={"year": year})
    assert response.status_code == 422, response.text


async def test_v2_author_amendments_year_is_bounded(v2_client, v2_world):
    author_id = next(iter(v2_world.authors.values()))
    response = await v2_client.get(f"/api/v1/authors/{author_id}/amendments", params={"year": HUGE})
    assert response.status_code == 422, response.text


async def test_v2_year_zero_means_all_years(v2_client, v2_world):
    person = v2_world.persons["cross"]
    for path in (f"/api/v1/people/{person}/amendments", f"/api/v1/people/{person}/quota"):
        all_years = await v2_client.get(path)
        zero = await v2_client.get(path, params={"year": 0})
        assert zero.status_code == 200 and all_years.status_code == 200
        assert zero.json() == all_years.json()
    top = await v2_client.get("/api/v1/graph/top-spenders", params={"limit": 5})
    top_zero = await v2_client.get("/api/v1/graph/top-spenders", params={"limit": 5, "year": 0})
    assert top_zero.status_code == 200 and top_zero.json() == top.json()


async def test_v2_deputy_alias_year_zero_and_bounds(v2_client, v2_world):
    camara_id = 9990601  # the sentinel deputy's Câmara id (tests/v2_sentinels.py)
    for suffix in ("amendments", "ceap"):
        path = f"/api/v1/deputies/{camara_id}/{suffix}"
        all_years = await v2_client.get(path)
        zero = await v2_client.get(path, params={"year": 0})
        assert zero.status_code == 200 and zero.json() == all_years.json()
        assert (await v2_client.get(path, params={"year": HUGE})).status_code == 422


@pytest.mark.parametrize("entity_id", [f"person_{HUGE}", f"author_{HUGE}", f"supplier_{HUGE}", f"deputy_{HUGE}", "person_0"])
async def test_v2_graph_expand_oversize_ids_are_400(v2_client, entity_id):
    response = await v2_client.get(f"/api/v1/graph/expand/{entity_id}")
    assert response.status_code == 400, response.text


async def test_v2_top_spenders_year_bounds(v2_client):
    for year in (HUGE, 10_000, -1):
        response = await v2_client.get("/api/v1/graph/top-spenders", params={"year": year})
        assert response.status_code == 422, response.text


# --- Câmara compatibility routes (n2: /deputies/99999999999 used to 500) -------------------------------------

@pytest.mark.parametrize("suffix", ["", "/amendments", "/ceap"])
@pytest.mark.parametrize("bad_id", [HUGE, INT32_MAX + 1, 0])
async def test_out_of_range_deputy_ids_are_422(client, suffix, bad_id):
    response = await client.get(f"/api/v1/deputies/{bad_id}{suffix}")
    assert response.status_code == 422, response.text


async def test_in_range_unknown_deputy_stays_404(client):
    assert (await client.get(f"/api/v1/deputies/{INT32_MAX}")).status_code == 404
