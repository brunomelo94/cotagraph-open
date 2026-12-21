"""Receita Federal registry card and QSA partners on the supplier routes (ADR-028 §6, journalism plan PR B2).
Real PostgreSQL on the v2 sentinel world (`tests/v2_sentinels.py`: `shared` has a registry and five partners,
`glued` a registry and one partner without a published document, `public` is not in the release). No mocks."""
import json
import re

import pytest

from app.queries.partners import PartnerPage
from app.queries.suppliers import SupplierProfile
from tests.v2_sentinels import CNPJ_GLUED, CNPJ_PUBLIC, CNPJ_SHARED, REGISTRY_SNAPSHOT

ELEVEN_DIGITS = re.compile(r"\d{11}")


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- registry card on the profile ----------------------------------------------------------------------------

async def test_profile_carries_the_registry_card(client, v2_world):
    profile = SupplierProfile.model_validate(await _get(client, f"/api/v1/companies/{CNPJ_SHARED}"))
    card = profile.registry
    assert card is not None
    assert (card.legal_name, card.legal_nature_code, card.legal_nature) == (
        "ZZTEST COMPARTILHADA COMERCIO LTDA", "2062", "Sociedade Empresária Limitada")
    assert (card.share_capital_brl, card.company_size, card.is_headquarters) == (
        150000.5, "Empresa de pequeno porte", True)
    assert (card.registration_status, str(card.registration_status_date), str(card.opening_date)) == (
        "Ativa", "2099-01-05", "2090-03-14")
    assert (card.cnae_main_code, card.cnae_main, card.cnae_secondary_codes) == (
        "4711302", "Comércio varejista de mercadorias em geral", ["4712100", "5611201"])
    assert (card.uf, card.municipality, card.snapshot) == ("BA", "SALVADOR", REGISTRY_SNAPSHOT)


async def test_registry_card_is_null_for_a_supplier_not_in_the_release(client, v2_world):
    profile = await _get(client, f"/api/v1/companies/{CNPJ_PUBLIC}")
    assert profile["registry"] is None
    by_id = await _get(client, f"/api/v1/suppliers/{v2_world.suppliers['airline']}")
    assert by_id["registry"] is None


async def test_registry_card_tolerates_missing_establishment_fields(client, v2_world):
    """A root present in `Empresas` but without an establishment row keeps the company fields and NULLs the rest."""
    card = (await _get(client, f"/api/v1/companies/{CNPJ_GLUED}"))["registry"]
    assert card["legal_name"] == "ZZTEST GLUED MEI"
    assert card["is_headquarters"] is False
    assert card["share_capital_brl"] is None and card["opening_date"] is None
    assert card["cnae_secondary_codes"] == []


async def test_registry_card_by_supplier_id_equals_the_cnpj_route(client, v2_world):
    by_cnpj = await _get(client, f"/api/v1/companies/{CNPJ_SHARED}")
    by_id = await _get(client, f"/api/v1/suppliers/{v2_world.suppliers['shared']}")
    assert by_cnpj["registry"] == by_id["registry"]


# --- partners -------------------------------------------------------------------------------------------------

async def test_partners_contract_and_order(client, v2_world):
    page = PartnerPage.model_validate(await _get(client, f"/api/v1/companies/{CNPJ_SHARED}/partners"))
    assert (page.total, page.snapshot) == (5, REGISTRY_SNAPSHOT)
    # entry date ascending (NULL last), then name; same date -> alphabetical
    assert [p.name for p in page.items] == [
        "ZZTEST HOLDING SA", "ZZTEST SOCIO FUNDADOR", "ZZTEST HOLDING FILIAL", "ZZTEST SOCIA TARDIA",
        "ZZTEST FOREIGN PARTNER",
    ]
    first = page.items[0]
    assert (first.kind, first.document, first.qualification, str(first.entry_date)) == (
        "legal_entity", "99906099", "Sócio", "2090-03-14")
    assert page.items[-1].entry_date is None


async def test_partner_document_is_the_receitas_mask_verbatim(client, v2_world):
    page = await _get(client, f"/api/v1/companies/{CNPJ_SHARED}/partners")
    documents = {p["name"]: p["document"] for p in page["items"]}
    assert documents["ZZTEST SOCIO FUNDADOR"] == "***654321**"
    assert documents["ZZTEST SOCIA TARDIA"] == "***123456**"
    assert documents["ZZTEST FOREIGN PARTNER"] == "***000000**"
    assert documents["ZZTEST HOLDING FILIAL"] == "99906099000155"  # a legal entity's CNPJ is public


async def test_no_natural_person_field_ever_holds_eleven_digits(client, v2_world):
    page = await _get(client, f"/api/v1/companies/{CNPJ_SHARED}/partners")
    people = [p for p in page["items"] if p["kind"] != "legal_entity"]
    assert len(people) == 3
    assert not ELEVEN_DIGITS.search(json.dumps(people))
    profile = await _get(client, f"/api/v1/companies/{CNPJ_SHARED}")
    assert not ELEVEN_DIGITS.search(json.dumps(profile["registry"]))


async def test_partner_item_never_exposes_the_matching_key_or_the_row_hash(client, v2_world):
    item = (await _get(client, f"/api/v1/companies/{CNPJ_SHARED}/partners"))["items"][0]
    assert set(item) == {"kind", "name", "document", "qualification", "entry_date"}


async def test_partners_paging_is_bounded_and_deterministic(client, v2_world):
    path = f"/api/v1/companies/{CNPJ_SHARED}/partners"
    first = await _get(client, path, limit=2, offset=0)
    second = await _get(client, path, limit=2, offset=2)
    tail = await _get(client, path, limit=2, offset=4)
    assert [first["total"], second["total"], tail["total"]] == [5, 5, 5]
    assert len(first["items"]) == len(second["items"]) == 2 and len(tail["items"]) == 1
    everything = await _get(client, path)
    assert first["items"] + second["items"] + tail["items"] == everything["items"]
    assert (await client.get(path, params={"limit": 0})).status_code == 422
    assert (await client.get(path, params={"limit": 201})).status_code == 422
    assert (await client.get(path, params={"offset": -1})).status_code == 422


async def test_a_partner_without_a_published_document_has_a_null_document(client, v2_world):
    page = await _get(client, f"/api/v1/companies/{CNPJ_GLUED}/partners")
    assert (page["total"], page["snapshot"]) == (1, REGISTRY_SNAPSHOT)
    assert [(p["name"], p["document"]) for p in page["items"]] == [("ZZTEST UNICO TITULAR", None)]


async def test_partners_of_a_supplier_outside_the_release_is_an_empty_page_not_a_404(client, v2_world):
    page = await _get(client, f"/api/v1/companies/{CNPJ_PUBLIC}/partners")
    assert page == {"total": 0, "snapshot": None, "items": []}
    by_id = await _get(client, f"/api/v1/suppliers/{v2_world.suppliers['public']}/partners")
    assert by_id == page


async def test_partners_by_supplier_id_equals_the_cnpj_route(client, v2_world):
    by_cnpj = await _get(client, f"/api/v1/companies/{CNPJ_SHARED}/partners")
    by_id = await _get(client, f"/api/v1/suppliers/{v2_world.suppliers['shared']}/partners")
    assert by_cnpj == by_id


@pytest.mark.parametrize("path", ["/api/v1/companies/99999999999999/partners", "/api/v1/suppliers/2147483000/partners"])
async def test_partners_of_an_unknown_supplier_404(client, v2_world, path):
    assert (await client.get(path)).status_code == 404


@pytest.mark.parametrize("path", ["/api/v1/companies/123/partners", "/api/v1/suppliers/0/partners",
                                  "/api/v1/suppliers/2147483648/partners"])
async def test_partners_path_is_validated(client, path):
    assert (await client.get(path)).status_code == 422
