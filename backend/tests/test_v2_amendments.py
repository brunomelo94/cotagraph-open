"""`GET /amendments/{code}` and the per-row `convenio_count` (journalism plan PR A3, ADR-023), on the v2
sentinel world (tests/v2_sentinels.py). Real PostgreSQL, no mocks; links are asserted as strings only."""
import pytest

from app.queries.amendments import AmendmentDetail, AmendmentPage


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_amendment_detail_contract(v2_client, v2_world):
    code = v2_world.amendment_codes["am_dep"]
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{code}"))
    assert (detail.code, detail.synthetic_code, detail.year) == (code, False, 2099)
    assert (detail.type, detail.amendment_type) == ("finalidade_definida", "Emenda Individual - Transferências com Finalidade Definida")
    author = detail.author
    assert (author.author_id, author.entity_id, author.kind) == (v2_world.authors["dep"], f"author_{v2_world.authors['dep']}", "deputy")
    assert (author.person_id, author.person_entity_id) == (v2_world.persons["dep"], f"person_{v2_world.persons['dep']}")
    assert author.pending_identification is False
    totals = detail.totals
    assert (totals.total_brl, totals.payment_count) == (1_000_000.0, 1)
    assert (str(totals.first_month), str(totals.last_month)) == ("2099-03-01", "2099-03-01")
    assert [(y.year, y.total_brl, y.payment_count) for y in totals.by_year] == [(2099, 1_000_000.0, 1)]
    [beneficiary] = detail.beneficiaries
    assert (beneficiary.entity_id, beneficiary.cnpj, beneficiary.kind) == ("beneficiary_99906001000100", "99906001000100", "company")
    assert (beneficiary.name, beneficiary.total_brl, beneficiary.payment_count) == ("ZZTEST COMPARTILHADA LTDA", 1_000_000.0, 1)
    assert beneficiary.links.portal == "https://portaldatransparencia.gov.br/pessoa-juridica/99906001000100"
    assert detail.links.portal_amendment == f"https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda={code}"


async def test_amendment_detail_lists_convenios_with_links_and_matched_convenente(v2_client, v2_world):
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{v2_world.amendment_codes['am_dep']}"))
    # newest publication first, unpublished last
    a, b = detail.convenios
    assert (a.convenio_number, a.convenente_name, a.object_description) == ("999001", "ZZTEST COMPARTILHADA LTDA", "OBRA ZZTEST A")
    assert (str(a.published_date), a.value_brl, a.type) == ("2099-01-10", 55_000.0, "finalidade_definida")
    assert a.convenente_entity_id == "beneficiary_99906001000100"
    assert a.links.portal == "https://portaldatransparencia.gov.br/convenios/999001"
    assert a.links.transferegov.startswith("https://discricionarias.transferegov.sistema.gov.br/")
    assert "sequencialConvenio=999001" in a.links.transferegov
    # unmatched convenente, non-numeric number: the row is shown, no entity link, no guessed URLs
    assert (b.convenio_number, b.convenente_name, b.object_description, b.published_date) == (
        "99A002", "ZZTEST PREFEITURA SEM CNPJ", None, None)
    assert b.convenente_entity_id is None
    assert (b.links.portal, b.links.transferegov) == (None, None)
    assert b.value_brl == 1_200.5


async def test_agreement_values_are_not_payments(v2_client, v2_world):
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{v2_world.amendment_codes['am_dep']}"))
    # payments total 1,000,000; the two convênio values (55,000 + 1,200.50) never enter it (ADR-023 §2)
    assert detail.totals.total_brl == 1_000_000.0
    assert detail.beneficiaries[0].total_brl == 1_000_000.0


async def test_shared_convenio_appears_on_each_of_its_amendments(v2_client, v2_world):
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{v2_world.amendment_codes['am_bancada']}"))
    assert [c.convenio_number for c in detail.convenios] == ["999001"]
    assert detail.convenios[0].type == "bancada"


async def test_amendment_without_convenios_has_an_empty_list(v2_client, v2_world):
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{v2_world.amendment_codes['am_sen']}"))
    assert detail.convenios == []
    # estorno nets inside the amendment (250,000 - 100)
    assert (detail.totals.total_brl, detail.totals.payment_count) == (249_900.0, 2)
    assert detail.beneficiaries[0].kind == "public_entity"


async def test_unresolved_author_is_flagged_and_masked_beneficiary_stays_aggregate(v2_client, v2_world):
    detail = AmendmentDetail.model_validate(await _get(v2_client, f"/api/v1/amendments/{v2_world.amendment_codes['am_unres']}"))
    assert detail.author.kind == "person_unresolved" and detail.author.pending_identification is True
    assert detail.author.person_id is None and detail.author.person_entity_id is None
    [beneficiary] = detail.beneficiaries
    assert (beneficiary.kind, beneficiary.cnpj, beneficiary.name) == ("individual_aggregate", None, "PESSOAS FÍSICAS (AGREGADO)")
    assert beneficiary.entity_id.startswith("supplier_") and beneficiary.links.portal is None


async def test_unknown_amendment_is_404(v2_client):
    response = await v2_client.get("/api/v1/amendments/209999800099")
    assert response.status_code == 404
    assert (await v2_client.get("/api/v1/amendments/SI-0a1b2c3d")).status_code == 404


@pytest.mark.parametrize("code", ["abc", "20246011000", "2024601100041", "SI-XYZ12345", "SI-0A1B2C3D", "20246011000a", "ZZTEST209901"])
async def test_malformed_amendment_code_is_422(v2_client, code):
    assert (await v2_client.get(f"/api/v1/amendments/{code}")).status_code == 422


async def test_convenio_count_on_person_and_author_amendment_rows(v2_client, v2_world):
    person = AmendmentPage.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['dep']}/amendments"))
    assert [(i.amendment_code, i.convenio_count) for i in person.items] == [(v2_world.amendment_codes["am_dep"], 2)]
    author = AmendmentPage.model_validate(await _get(v2_client, f"/api/v1/authors/{v2_world.authors['bancada']}/amendments"))
    assert [(i.amendment_code, i.convenio_count) for i in author.items] == [(v2_world.amendment_codes["am_bancada"], 1)]
    # no convênio rows: zero, not null
    sen = AmendmentPage.model_validate(await _get(v2_client, f"/api/v1/people/{v2_world.persons['sen']}/amendments"))
    assert [i.convenio_count for i in sen.items] == [0]
    # per-amendment count, not multiplied by payment rows or by the number of supplier/year rows
    assert person.total == 1


async def test_deputy_compatibility_route_carries_convenio_count(v2_client, v2_world):
    page = await _get(v2_client, "/api/v1/deputies/9990601/amendments")
    assert page["items"][0]["convenio_count"] == 2
