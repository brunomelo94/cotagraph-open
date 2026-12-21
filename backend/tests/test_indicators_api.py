"""Indicators API and downloads (journalism plan PR A6, ADR-024; CSV rework): the catalogue, the filtered
rows, `export.csv`, the per-row `evidence.csv` and the LEIA-ME texts next to them. Real PostgreSQL, no mocks: the indicator sentinel world
(tests/indicator_world.py, year 2099) plus three extra payments and two convênios seeded here so evidence
has an unresolved author, a masked beneficiary and convênio numbers to carry. Every list assertion filters
on `year=2099`, so real rows of a developer's database never leak into an assertion."""
import csv
import io
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.queries import indicators as ind
from tests.conftest import _sync_db_url

CODES = ("sobreposicao", "autor_unico", "concentracao_autor", "concentracao_coletiva", "cota_compartilhada",
         "fora_da_uf", "recorrencia", "inicio_recente", "dirigente_comum")
TITLES = {
    "sobreposicao": "Fornecedor pago por emendas e pela cota parlamentar",
    "autor_unico": "Fornecedor com pagamentos concentrados em único autor",
    "concentracao_autor": "Parlamentar com orçamento concentrado em um beneficiário",
    "concentracao_coletiva": "Ente público financiado majoritariamente por um autor coletivo",
    "cota_compartilhada": "Fornecedor da cota compartilhado por parlamentares da mesma UF nas duas Casas",
    "fora_da_uf": "Empresa beneficiária fora da UF do mandato do autor",
    "recorrencia": "Par autor–beneficiário recorrente em vários anos",
    "inicio_recente": "Fornecedor com início de atividade recente",
    "dirigente_comum": "Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar",
}
FORBIDDEN = ("fraude", "corrup", "desvio", "suspeit", "esquema", "laranja", "nepotismo", "captur", "irregular",
             "fachada")
EXTRA_FILE = "TEST-backend-indicators-api"
LIST_HEADERS = {
    "sobreposicao": ["Posição", "Fornecedor", "CNPJ", "Natureza jurídica", "UF do fornecedor", "Anos com pagamento",
                     "Emendas (R$)", "Cota parlamentar (R$)", "Pagadores da cota", "Total (R$)"],
    "autor_unico": ["Posição", "Ano", "Fornecedor", "CNPJ", "Natureza jurídica", "UF do fornecedor", "Principal autor",
                    "Partido", "UF do autor", "Casa", "Parcela do principal autor (%)",
                    "Valor do principal autor (R$)", "Autores distintos", "Total de emendas no ano (R$)"],
    "concentracao_autor": ["Posição", "Ano", "Parlamentar", "Partido", "UF do parlamentar", "Casa",
                           "Principal beneficiário", "CNPJ do principal beneficiário", "Natureza jurídica",
                           "Parcela do principal beneficiário (%)", "Valor do principal beneficiário (R$)",
                           "Beneficiários no ano", "Total de emendas no ano (R$)"],
    "concentracao_coletiva": ["Posição", "Ano", "Ente público", "CNPJ", "UF do ente", "Tipo de autor coletivo",
                              "Principal autor coletivo", "Parcela do principal autor coletivo (%)",
                              "Valor do principal autor (R$)", "Autores distintos", "Total de emendas no ano (R$)"],
    "cota_compartilhada": ["Posição", "Ano", "Fornecedor", "CNPJ", "UF do fornecedor", "Parlamentares",
                           "UF dos parlamentares", "Casas", "Total da cota no ano (R$)"],
    "fora_da_uf": ["Posição", "Ano", "Parlamentar", "Partido", "UF do parlamentar", "Casa", "Fornecedor", "CNPJ",
                   "Natureza jurídica", "UF do fornecedor", "Valor pago fora da UF no ano (R$)"],
    "recorrencia": ["Posição", "Autor", "Tipo de autor", "Partido", "UF do autor", "Casa", "Beneficiário", "CNPJ",
                    "Natureza jurídica", "UF do beneficiário", "Anos com pagamento", "Anos distintos",
                    "Total pago no período (R$)"],
    "inicio_recente": ["Posição", "Fornecedor", "CNPJ", "Natureza jurídica", "UF do fornecedor", "Início de atividade",
                       "Mês do primeiro pagamento", "Dias até o primeiro pagamento", "Anos com pagamento",
                       "Emendas nos primeiros 12 meses (R$)", "Cota parlamentar nos primeiros 12 meses (R$)",
                       "Pagadores", "Total nos primeiros 12 meses (R$)"],
    "dirigente_comum": ["Posição", "Parlamentar", "Partido", "UF do parlamentar", "Casa", "Entidade principal",
                        "CNPJ da entidade principal", "Entidades (nome e CNPJ)", "Naturezas jurídicas",
                        "Entidades no conjunto", "Pessoas do QSA em comum",
                        "Parcela do parlamentar no recebido de cada entidade (em %)",
                        "Menor parcela do parlamentar no recebido (%)", "Caminho do pagamento por entidade",
                        "Caminho do pagamento", "Anos com pagamento", "Mês do primeiro pagamento",
                        "Total pago pelo parlamentar às entidades (R$)"],
}
EVIDENCE_AMENDMENT = ["Código da emenda", "Ano da emenda", "Tipo de emenda", "Autor", "Mês do pagamento",
                      "Beneficiário", "CNPJ do beneficiário", "Convênios", "Valor pago (R$)", "Arquivo de origem",
                      "Identificador da linha na fonte"]
EVIDENCE_QUOTA = ["Casa", "Parlamentar", "Mês da despesa", "Data da despesa", "Categoria", "Número do documento",
                  "Fornecedor", "CNPJ do fornecedor", "Valor líquido (R$)", "Arquivo de origem",
                  "Identificador da linha na fonte"]
EVIDENCE_BOTH = ["Tipo de pagamento", "Período (mm/aaaa)", "Autor ou parlamentar", "Casa",
                 "Beneficiário ou fornecedor", "CNPJ", "Valor (R$)", "Código da emenda", "Tipo de emenda",
                 "Convênios", "Data da despesa", "Categoria", "Número do documento", "Arquivo de origem",
                 "Identificador da linha na fonte"]
EVIDENCE_HEADERS = {"sobreposicao": EVIDENCE_BOTH, "inicio_recente": EVIDENCE_BOTH,
                    "cota_compartilhada": EVIDENCE_QUOTA}   # the rest: amendment
# Internal identifiers that must never be a user column (problem 3 of the CSV fix plan).
INTERNAL_HEADER_WORDS = ("row_key", "entity_id", "siop", "legal_nature_group", "payer_kind", "measure_brl")


@pytest.fixture(scope="module")
def world(iw):
    """`iw` plus: an unresolved author paying `cap` R$ 100,000 (an author the API must never name), the
    senator paying R$ 1,000,000 to a masked individual aggregate (inside the senator's year total, never
    named), two convênios on the deputy's amendment, and loaded-source rows for the provenance header."""
    from tests.indicator_world import _hash
    from tests.v2_sentinels import refresh_read_model

    engine = create_engine(_sync_db_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            for i, (am, sup, month, value) in enumerate([
                ("unres", "cap", "2099-04-01", "100000"), ("sen", "indiv_x", "2099-04-01", "1000000"),
            ]):
                conn.execute(text(
                    "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, "
                    "value_brl, source_file, source_row_hash) VALUES (:a, 'finalidade_definida', :m, :s, :v, :f, :h)"
                ), {"a": iw.amendments[am], "m": month, "s": iw.suppliers[sup], "v": Decimal(value),
                    "f": EXTRA_FILE, "h": _hash(f"api-extra{i}")})
            for n, number in enumerate(("999991", "99A992")):
                conn.execute(text(
                    "INSERT INTO amendment_convenio (amendment_id, convenio_number, type, convenente_name, "
                    "value_brl, source_file, source_row_hash) VALUES (:a, :n, 'finalidade_definida', 'ZZTEST', 10, "
                    ":f, :h)"
                ), {"a": iw.amendments["dep"], "n": number, "f": EXTRA_FILE, "h": _hash(f"api-conv{n}")})
            for source, loaded in (("cgu_amendments", "2098-11-09 12:00:00+00"), ("ceap", "2098-11-08 08:30:00+00"),
                                   ("ceaps", "2098-11-08 09:45:00+00"), ("v2_read_model", "2098-11-10 07:15:00+00")):
                conn.execute(text(
                    "INSERT INTO dataset_partition (source, partition_key, loaded_at, source_rows, persisted_rows, "
                    "status) VALUES (:s, 'TEST-API-2099', :l, 1, 1, 'ok')"
                ), {"s": source, "l": loaded})
            refresh_read_model(conn)
        yield iw
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM amendment_convenio WHERE source_file = :f"), {"f": EXTRA_FILE})
            conn.execute(text("DELETE FROM amendment_payment WHERE source_file = :f"), {"f": EXTRA_FILE})
            conn.execute(text("DELETE FROM dataset_partition WHERE partition_key = 'TEST-API-2099'"))
            refresh_read_model(conn)
        engine.dispose()


async def _json(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _rows(client, code, **params):
    query = {"year": 2099, "limit": 200, **params}
    return (await _json(client, f"/api/v1/indicators/{code}", **query))["items"]


def _csv(response):
    """(header, dict rows) of a CSV response, asserting it is a pure table with the Brazilian conventions: the
    header is line 1 (no comment or prose lines), every line has as many cells as the header."""
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    assert response.content.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM for Excel"
    body = response.content.decode("utf-8-sig")
    assert not body.startswith("#") and "\n#" not in body, "no comment lines in the CSV"
    reader = list(csv.reader(io.StringIO(body, newline=""), delimiter=";"))
    assert reader and all(len(r) == len(reader[0]) for r in reader), "a rectangular table"
    assert int(response.headers["x-row-count"]) == len(reader) - 1
    return reader[0], [dict(zip(reader[0], r)) for r in reader[1:]]


def _filename(response) -> str:
    return re.search(r'filename="([^"]+)"', response.headers["content-disposition"]).group(1)


def _num(value: str) -> Decimal:
    """Parse the decimal comma of the Brazilian convention."""
    assert "." not in value, value
    return Decimal(value.replace(",", "."))


# --- catalogue ------------------------------------------------------------------------------------------

async def test_catalogue_lists_the_nine_indicators_with_the_disclaimer(client, world):
    body = await _json(client, "/api/v1/indicators")
    assert [i["code"] for i in body["indicators"]] == list(CODES)
    assert {i["code"]: i["title"] for i in body["indicators"]} == TITLES
    assert body["disclaimer"].startswith("Aviso legal e metodológico:")
    assert "não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade" in body["disclaimer"]
    for item in body["indicators"]:
        assert set(item) >= {"code", "title", "grain", "formula", "ranked_by", "thresholds", "filters", "has_year",
                             "row_count", "sources", "disclaimer"}, item
        assert item["thresholds"] and all({"label", "value", "unit"} <= set(t) for t in item["thresholds"])
        assert item["row_count"] >= 0 and "year" in item["filters"] and "legal_nature_group" in item["filters"]
        assert item["disclaimer"] == body["disclaimer"]
    counts = {i["code"]: i["row_count"] for i in body["indicators"]}
    assert counts["concentracao_coletiva"] >= 2 and counts["sobreposicao"] >= 1


async def test_catalogue_wording_is_neutral(client):
    body = await _json(client, "/api/v1/indicators")
    for item in body["indicators"]:
        blob = " ".join([item["title"], item["formula"], item["grain"], *[t["label"] for t in item["thresholds"]]])
        for word in FORBIDDEN:
            assert word not in blob.lower(), (item["code"], word)


def _docs_dir() -> Path:
    for candidate in (Path("/app/docs"), Path(__file__).resolve().parents[2] / "docs"):
        if (candidate / "data" / "indicators_methodology.md").is_file():
            return candidate
    pytest.fail("docs/data/indicators_methodology.md not reachable: mount ./docs into the backend container")


def test_registry_mirrors_the_methodology_doc():
    """The registry mirrors docs/data/indicators_methodology.md: titles, the disclaimer verbatim and every money
    and percentage threshold in the rule column."""
    doc = (_docs_dir() / "data" / "indicators_methodology.md").read_text(encoding="utf-8")
    rows = {m.group(1): m for m in re.finditer(r"^\| `(\w+)` \| ([^|]+) \| ([^|]+) \| ([^|]+) \|", doc, re.M)}
    assert set(rows) == set(CODES)
    for code, definition in ind.INDICATORS.items():
        assert rows[code].group(2).strip() == definition.title, code
        rule = rows[code].group(4)
        for t in definition.thresholds:
            if t.unit == "brl":
                assert "R$ " + f"{t.value:,.0f}".replace(",", ".") in rule, (code, t)
            elif t.unit == "pct":
                assert f"{t.value:g} %" in rule, (code, t)
    block = doc.split("## Mandatory disclaimer", 1)[1]
    quoted = " ".join(line[2:] for line in block.splitlines() if line.startswith("> "))
    assert re.sub(r"\s+", " ", quoted.replace("**", "")).strip() == ind.DISCLAIMER_PT


# --- rows -----------------------------------------------------------------------------------------------

EXPECTED_SUPPLIERS = {
    "sobreposicao": {"ov"},
    "autor_unico": {"cap", "loc", "xh"},
    "concentracao_autor": {"fund"},                 # the top beneficiary of the senator
    "concentracao_coletiva": {"st", "st_com"},
    "cota_compartilhada": {"cs"},
    "fora_da_uf": {"cap", "split", "xh"},
    "recorrencia": {"rec", "rec_col"},
    "inicio_recente": {"rc_new", "rc_quota", "rc_mix"},
    "dirigente_comum": {"dc_a", "dc_cam"},          # the lead entity of each group
}


@pytest.mark.parametrize("code", CODES)
async def test_each_indicator_lists_exactly_its_sentinel_rows(client, world, code):
    page = await _json(client, f"/api/v1/indicators/{code}", year=2099)
    assert page["code"] == code and page["title"] == TITLES[code]
    assert page["disclaimer"].startswith("Aviso legal e metodológico:")
    assert page["total"] == len(page["items"]) == len(EXPECTED_SUPPLIERS[code])
    names = {r["supplier"]["name"] for r in page["items"]}
    assert names == {f"ZZTEST IND {key.upper()} LTDA" for key in EXPECTED_SUPPLIERS[code]}


async def test_row_shape_of_a_person_grain_indicator(client, world):
    rows = {r["supplier"]["name"]: r for r in await _rows(client, "autor_unico")}
    cap = rows["ZZTEST IND CAP LTDA"]
    assert cap["row_key"] == f"supplier_{world.suppliers['cap']}.2099"
    assert (cap["year"], cap["legal_nature_group"], cap["supplier_uf"], cap["author_uf"], cap["party"],
            cap["house"]) == (2099, "for_profit", "SP", "BA", "PX", "camara")
    # the unresolved author's R$ 100,000 is inside the denominator but never a payer and never named
    assert (cap["total_brl"], cap["top_brl"], cap["share_pct"], cap["payer_count"]) == (
        700000.0, 600000.0, 85.7, 1)
    assert cap["measure_brl"] == 600000.0
    assert cap["supplier"] == {"entity_id": "beneficiary_99907005000100", "name": "ZZTEST IND CAP LTDA",
                               "cnpj": "99907005000100", "kind": "company"}
    assert cap["payer"] == {"entity_id": f"person_{world.persons['dep']}", "name": "ZZTEST IND DEPUTADO",
                            "kind": "person"}
    assert cap["payers"] == [] and cap["rank"] >= 1


async def test_row_shape_of_a_collective_author_and_of_a_supplier_only_indicator(client, world):
    [coletiva] = [r for r in await _rows(client, "concentracao_coletiva") if r["supplier"]["name"] == "ZZTEST IND ST LTDA"]
    assert coletiva["payer"] == {"entity_id": f"author_{world.authors['bancada']}",
                                 "name": "ZZTEST IND AUTOR BANCADA", "kind": "bancada"}
    assert (coletiva["legal_nature_group"], coletiva["share_pct"], coletiva["author_uf"], coletiva["rank"]) == (
        "public", 100.0, "BA", 1)
    [sobre] = await _rows(client, "sobreposicao")
    assert sobre["payer"] is None and sobre["year"] is None and sobre["years"] == [2099]
    assert (sobre["amendment_brl"], sobre["quota_brl"], sobre["total_brl"], sobre["payer_count"]) == (
        8000.0, 7000.0, 15000.0, 2)
    assert sobre["row_key"] == f"supplier_{world.suppliers['ov']}"


async def test_cota_compartilhada_names_its_parliamentarians(client, world):
    [row] = await _rows(client, "cota_compartilhada")
    assert row["houses"] == ["camara", "senado"] and row["house"] is None and row["author_uf"] == "BA"
    assert sorted((p["name"], p["kind"]) for p in row["payers"]) == [
        ("ZZTEST IND DEPUTADO", "person"), ("ZZTEST IND SENADORA BAHIA", "person")]
    assert all(p["entity_id"].startswith("person_") for p in row["payers"])


async def test_concentracao_autor_row_names_the_person_and_the_top_beneficiary_only(client, world):
    [row] = await _rows(client, "concentracao_autor")
    assert row["payer"]["name"] == "ZZTEST IND SENADOR"
    assert row["supplier"]["name"] == "ZZTEST IND FUND LTDA"
    # the senator's R$ 1,000,000 to a masked aggregate is part of the denominator (10.6M), never named
    assert (row["total_brl"], row["top_brl"], row["share_pct"], row["beneficiary_count"]) == (
        10600000.0, 6000000.0, 56.6, 4)


async def test_recorrencia_rows_have_years_and_both_payer_kinds(client, world):
    rows = {r["supplier"]["name"]: r for r in await _rows(client, "recorrencia")}
    person = rows["ZZTEST IND REC LTDA"]
    assert (person["year"], person["years"], person["year_count"], person["total_brl"]) == (
        None, [2097, 2098, 2099], 3, 600000.0)
    assert person["payer"]["kind"] == "person"
    assert rows["ZZTEST IND REC_COL LTDA"]["payer"]["kind"] == "bancada"


async def test_inicio_recente_rows_carry_the_opening_date_and_the_first_payment(client, world):
    rows = {r["supplier"]["name"]: r for r in await _rows(client, "inicio_recente")}
    new = rows["ZZTEST IND RC_NEW LTDA"]
    assert (new["opening_date"], new["first_payment_month"], new["days_to_first_payment"]) == (
        "2098-11-21", "2099-03-01", 100)
    assert (new["total_brl"], new["amendment_brl"], new["quota_brl"], new["payer_count"]) == (
        95000.0, 95000.0, 0.0, 1)
    assert (new["legal_nature_group"], new["supplier_uf"], new["years"], new["year"], new["payer"]) == (
        "for_profit", "BA", [2099], None, None)
    assert new["rank"] == 1 and new["measure_brl"] == 95000.0
    quota_only = rows["ZZTEST IND RC_QUOTA LTDA"]
    assert (quota_only["quota_brl"], quota_only["payer_count"], quota_only["supplier_uf"]) == (85000.0, 2, "BA")
    # the other indicators' rows have no opening date
    [sobre] = await _rows(client, "sobreposicao")
    assert (sobre["opening_date"], sobre["first_payment_month"], sobre["days_to_first_payment"]) == (None, None, None)


async def test_inicio_recente_filters(client, world):
    async def names(**params):
        return {r["supplier"]["name"].split()[2] for r in await _rows(client, "inicio_recente", **params)}

    assert await names() == {"RC_NEW", "RC_QUOTA", "RC_MIX"}
    assert await names(uf="BA") == {"RC_NEW", "RC_QUOTA", "RC_MIX"}
    assert await names(uf="SP") == set()
    assert await names(legal_nature_group="for_profit") == {"RC_NEW", "RC_QUOTA", "RC_MIX"}
    assert await names(legal_nature_group="nonprofit") == set()
    assert await names(min_brl=90000) == {"RC_NEW"}
    assert await names(year=2098) == set()
    for params in ({"house": "camara"}, {"party": "PX"}, {"author_kind": "person"}):
        assert (await client.get("/api/v1/indicators/inicio_recente", params=params)).status_code == 422


async def test_dirigente_comum_rows_carry_every_entity_with_its_concentration_and_payment_path(client, world):
    rows = {r["supplier"]["name"]: r for r in await _rows(client, "dirigente_comum")}
    dep = rows["ZZTEST IND DC_A LTDA"]
    ids = sorted((world.suppliers["dc_a"], world.suppliers["dc_b"]))
    assert dep["row_key"] == f"person_{world.persons['dep']}.suppliers_{ids[0]}_{ids[1]}"
    assert dep["payer"] == {"entity_id": f"person_{world.persons['dep']}", "name": "ZZTEST IND DEPUTADO",
                            "kind": "person"}
    assert (dep["author_uf"], dep["party"], dep["house"], dep["years"], dep["year"]) == (
        "BA", "PX", "camara", [2099], None)
    assert (dep["total_brl"], dep["measure_brl"], dep["share_pct"], dep["rank"]) == (180000.0, 180000.0, 80.0, 1)
    assert (dep["entity_count"], dep["partner_count"], dep["payment_path"], dep["first_payment_month"]) == (
        2, 2, "misto", "2099-03-01")
    assert [(e["supplier"]["name"], e["supplier"]["cnpj"] is not None, e["paid_brl"], e["share_pct"],
             e["payment_path"], e["legal_nature_group"], e["supplier_uf"]) for e in dep["entities"]] == [
        ("ZZTEST IND DC_A LTDA", True, 120000.0, 80.0, "convenio", "for_profit", "BA"),
        ("ZZTEST IND DC_B LTDA", True, 60000.0, 100.0, "direto", "for_profit", "BA")]
    assert dep["entities"][0]["supplier"] == dep["supplier"]
    cross = rows["ZZTEST IND DC_CAM LTDA"]
    assert (cross["payer"]["name"], cross["house"], cross["payment_path"], cross["partner_count"]) == (
        "ZZTEST IND CRUZADO", "senado", "direto", 1)
    # the other indicators' rows have no entity list
    [sobre] = await _rows(client, "sobreposicao")
    assert (sobre["entities"], sobre["entity_count"], sobre["partner_count"], sobre["payment_path"]) == (
        [], None, None, None)


async def test_dirigente_comum_filters(client, world):
    async def names(**params):
        return {r["supplier"]["name"].split()[2] for r in await _rows(client, "dirigente_comum", **params)}

    assert await names() == {"DC_A", "DC_CAM"}
    assert await names(uf="BA") == {"DC_A"} and await names(uf="ES") == {"DC_CAM"}
    assert await names(house="senado") == {"DC_CAM"} and await names(party="PX") == {"DC_A"}
    assert await names(legal_nature_group="for_profit") == {"DC_A", "DC_CAM"}   # any entity of the set
    assert await names(legal_nature_group="nonprofit") == set()
    assert await names(author_kind="person") == {"DC_A", "DC_CAM"}
    assert await names(author_kind="bancada") == set()
    assert await names(min_brl=100000) == {"DC_A"}
    assert await names(year=2098) == set()


async def test_dirigente_comum_evidence_is_the_parliamentarians_payments_to_the_entities(client, world):
    row = next(r for r in await _rows(client, "dirigente_comum") if r["supplier"]["name"] == "ZZTEST IND DC_A LTDA")
    _, evidence = await _evidence(client, "dirigente_comum", row["row_key"])
    # the column lists the convênios of each amendment; dc_b's amendment (`dep`) has two that name no entity, so
    # dc_b is still a direct payment (the path counts only a convênio whose convenente is the entity)
    assert sorted((e["Beneficiário"], _num(e["Valor pago (R$)"]), e["Convênios"]) for e in evidence) == [
        ("ZZTEST IND DC_A LTDA", Decimal("120000.00"), "999993"),
        ("ZZTEST IND DC_B LTDA", Decimal("60000.00"), "999991, 99A992")]
    assert all(e["Autor"] == "ZZTEST IND AUTOR DEP" for e in evidence)   # never the unresolved author's R$ 30,000
    _, readme = await _readme(client, f"/api/v1/indicators/dirigente_comum/{row['row_key']}/leia-me.txt")
    assert "Entidades: ZZTEST IND DC_A LTDA; ZZTEST IND DC_B LTDA" in readme
    assert "Parlamentar: ZZTEST IND DEPUTADO" in readme and "R$ 180.000,00" in readme


async def test_dirigente_comum_export_lists_every_entity(client, world):
    _, rows = _csv(await client.get("/api/v1/indicators/dirigente_comum/export.csv", params={"year": 2099}))
    dep = next(r for r in rows if r["Entidade principal"] == "ZZTEST IND DC_A LTDA")
    from tests.indicator_world import SUPPLIERS
    cnpj_a = f"99.907.0{list(SUPPLIERS).index('dc_a') + 1:02d}/0001-00"
    assert dep["CNPJ da entidade principal"] == cnpj_a
    assert dep["Entidades (nome e CNPJ)"].startswith(f"ZZTEST IND DC_A LTDA ({cnpj_a}); ZZTEST IND DC_B LTDA (")
    assert (dep["Parcela do parlamentar no recebido de cada entidade (em %)"],
            dep["Menor parcela do parlamentar no recebido (%)"]) == ("80,0; 100,0", "80,0")
    assert (dep["Caminho do pagamento por entidade"], dep["Caminho do pagamento"]) == (
        "Convênio; Pagamento direto", "Convênio e pagamento direto")
    assert (dep["Naturezas jurídicas"], dep["Entidades no conjunto"], dep["Pessoas do QSA em comum"]) == (
        "Empresas (fins lucrativos)", "2", "2")
    assert (dep["Parlamentar"], dep["Casa"], dep["Mês do primeiro pagamento"]) == (
        "ZZTEST IND DEPUTADO", "Câmara", "03/2099")
    assert dep["Total pago pelo parlamentar às entidades (R$)"] == "180000,00"


async def test_default_order_is_year_descending_then_rank(client, world):
    rows = await _rows(client, "concentracao_coletiva")
    assert [r["rank"] for r in rows] == sorted(r["rank"] for r in rows)
    assert [r["supplier"]["name"] for r in rows[:2]] == ["ZZTEST IND ST LTDA", "ZZTEST IND ST_COM LTDA"]


async def test_filters_narrow_the_rows(client, world):
    async def names(code, **params):
        return {r["supplier"]["name"].split()[2] for r in await _rows(client, code, **params)}

    assert await names("autor_unico") == {"CAP", "LOC", "XH"}
    assert await names("autor_unico", legal_nature_group="for_profit") == {"CAP", "LOC", "XH"}
    assert await names("autor_unico", legal_nature_group="nonprofit") == set()
    assert await names("autor_unico", house="senado") == {"XH"}
    assert await names("autor_unico", house="camara") == {"CAP", "LOC"}
    assert await names("autor_unico", party="PX") == {"CAP", "LOC"}
    assert await names("autor_unico", uf="ES") == {"XH"}
    assert await names("autor_unico", author_kind="person") == {"CAP", "LOC", "XH"}
    assert await names("autor_unico", author_kind="bancada") == set()
    assert await names("autor_unico", min_brl=650000) == {"LOC"}          # measure = the top author's money
    assert await names("recorrencia", author_kind="bancada") == {"REC_COL"}
    assert await names("recorrencia", author_kind="person") == {"REC"}
    assert await names("concentracao_coletiva", legal_nature_group="public", min_brl=5500000) == {"ST"}
    assert await names("cota_compartilhada", legal_nature_group="unknown") == {"CS"}
    assert await names("cota_compartilhada", house="senado") == {"CS"}     # both houses are in the cluster
    assert await names("sobreposicao", uf="BA") == {"OV"}                  # no author side: the supplier's UF
    assert await names("sobreposicao", uf="SP") == set()
    assert await names("sobreposicao", year=2098) == set()                 # `years` of a no-year view


async def test_year_filter_on_a_multi_year_view_matches_any_of_its_years(client, world):
    page = await _json(client, "/api/v1/indicators/recorrencia", year=2097, limit=200)
    assert {r["supplier"]["name"] for r in page["items"]} >= {"ZZTEST IND REC LTDA", "ZZTEST IND REC_COL LTDA"}


async def test_limit_and_offset_page_the_ranked_rows(client, world):
    first = await _json(client, "/api/v1/indicators/concentracao_coletiva", year=2099, limit=1)
    second = await _json(client, "/api/v1/indicators/concentracao_coletiva", year=2099, limit=1, offset=1)
    assert first["total"] == second["total"] == 2
    assert [r["supplier"]["name"] for r in first["items"]] == ["ZZTEST IND ST LTDA"]
    assert [r["supplier"]["name"] for r in second["items"]] == ["ZZTEST IND ST_COM LTDA"]
    past = await _json(client, "/api/v1/indicators/concentracao_coletiva", year=2099, offset=5)
    assert past["total"] == 2 and past["items"] == []


async def test_unknown_code_is_404(client, world):
    for path in ("/api/v1/indicators/nope", "/api/v1/indicators/nope/export.csv",
                 "/api/v1/indicators/nope/supplier_1/evidence.csv"):
        assert (await client.get(path)).status_code == 404, path


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"limit": 201}, {"offset": -1}, {"offset": 2**31}, {"year": -1}, {"year": 10000},
    {"min_brl": -1}, {"legal_nature_group": "banana"}, {"house": "x"}, {"author_kind": "deputy"}, {"uf": "BAH"},
    {"party": "X" * 41}, {"year": "abc"},
])
async def test_bad_filters_are_422(client, world, params):
    assert (await client.get("/api/v1/indicators/recorrencia", params=params)).status_code == 422
    if "limit" not in params and "offset" not in params:          # the export has no paging parameters
        assert (await client.get("/api/v1/indicators/recorrencia/export.csv", params=params)).status_code == 422


async def test_a_filter_the_indicator_does_not_have_is_422(client, world):
    for code, param in (("sobreposicao", "house"), ("sobreposicao", "party"), ("sobreposicao", "author_kind"),
                        ("concentracao_coletiva", "house"), ("concentracao_coletiva", "party"),
                        ("cota_compartilhada", "author_kind")):
        response = await client.get(f"/api/v1/indicators/{code}", params={param: "camara" if param == "house" else "PX"})
        assert response.status_code == 422, (code, param)
        assert param in response.text
    catalogue = {i["code"]: i for i in (await _json(client, "/api/v1/indicators"))["indicators"]}
    assert "house" not in catalogue["sobreposicao"]["filters"] and "house" in catalogue["autor_unico"]["filters"]


# --- list export ----------------------------------------------------------------------------------------

async def test_export_csv_matches_the_json_list(client, world):
    response = await client.get("/api/v1/indicators/concentracao_coletiva/export.csv", params={"year": 2099})
    header, rows = _csv(response)
    assert header == LIST_HEADERS["concentracao_coletiva"]
    listed = await _json(client, "/api/v1/indicators/concentracao_coletiva", year=2099, limit=200)
    assert len(rows) == listed["total"] == 2                           # the whole list, never one page
    assert [r["Ente público"] for r in rows] == [r["supplier"]["name"] for r in listed["items"]]
    first = rows[0]
    assert first["Ente público"] == "ZZTEST IND ST LTDA" and first["Tipo de autor coletivo"] == "Bancada estadual"
    assert first["Principal autor coletivo"] == "ZZTEST IND AUTOR BANCADA"
    assert (first["Ano"], first["Posição"]) == ("2099", "1")
    assert _num(first["Total de emendas no ano (R$)"]) == Decimal("6000000.00")
    assert first["Total de emendas no ano (R$)"] == "6000000,00"
    assert first["Parcela do principal autor coletivo (%)"] == "100,0"
    assert first["CNPJ"] == "99.907.012/0001-00"                       # formatted text, leading digits kept
    assert first["UF do ente"] == "BA"


@pytest.mark.parametrize("code", CODES)
async def test_every_export_is_a_clean_table_with_portuguese_headers(client, world, code):
    """Line 1 is the header; the columns are the indicator's own, in Portuguese, with no internal identifier."""
    response = await client.get(f"/api/v1/indicators/{code}/export.csv", params={"year": 2099})
    header, rows = _csv(response)
    assert header == LIST_HEADERS[code]
    assert len(set(header)) == len(header)
    assert not [h for h in header for word in INTERNAL_HEADER_WORDS if word in h.lower()]
    assert rows, code
    for row in rows:                                                     # a column the indicator has is never blank
        assert row["Posição"].isdigit()
        assert not any(re.fullmatch(r"(person|author|supplier|beneficiary)_\d+.*", v) for v in row.values()), row
        assert not any(v in ("unknown", "for_profit", "public", "nonprofit", "person", "bancada", "camara", "senado",
                             "relator", "comissao") for v in row.values()), row   # enums are translated
        assert not any("|" in v for v in row.values()), row            # lists are `, ` or ` e ` joined
        for cell in (v for k, v in row.items() if k.startswith("CNPJ") and v):
            assert re.fullmatch(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", cell), cell
    # the old union schema is gone: one indicator's file has no column of another's
    assert LIST_HEADERS["recorrencia"] != LIST_HEADERS["sobreposicao"]


async def test_list_cells_are_translated_and_formatted(client, world):
    _, rows = _csv(await client.get("/api/v1/indicators/recorrencia/export.csv", params={"year": 2099}))
    by_name = {r["Beneficiário"]: r for r in rows}
    rec = by_name["ZZTEST IND REC LTDA"]
    assert rec["Natureza jurídica"] == "Empresas (fins lucrativos)" and rec["Tipo de autor"] == "Parlamentar"
    assert rec["Anos com pagamento"] == "2097, 2098, 2099" and rec["Anos distintos"] == "3"
    assert (rec["Casa"], rec["Partido"], rec["UF do autor"]) == ("Câmara", "PX", "BA")
    assert rec["Total pago no período (R$)"] == "600000,00"
    col = by_name["ZZTEST IND REC_COL LTDA"]
    assert col["Natureza jurídica"] == "Entes públicos" and col["Tipo de autor"] == "Bancada estadual"
    assert col["Casa"] == "" and col["Partido"] == ""
    _, rows = _csv(await client.get("/api/v1/indicators/cota_compartilhada/export.csv", params={"year": 2099}))
    assert [(r["Casas"], r["UF dos parlamentares"]) for r in rows] == [("Câmara e Senado", "BA")]
    assert "ZZTEST IND DEPUTADO" in rows[0]["Parlamentares"] and "; " in rows[0]["Parlamentares"]
    _, rows = _csv(await client.get("/api/v1/indicators/sobreposicao/export.csv", params={"year": 2099}))
    assert rows[0]["Anos com pagamento"] == "2099"
    assert rows[0]["Natureza jurídica"] == "Empresas (fins lucrativos)"


@pytest.mark.parametrize("code", CODES)
async def test_every_export_loads_as_a_table_in_python_csv_and_pandas(client, world, code):
    """What a spreadsheet user does: open the file and use the first line as the header. The decimal comma and
    the formatted CNPJ survive pandas (`sep=';'`, `decimal=','`), and the money columns arrive as numbers."""
    import pandas as pd

    response = await client.get(f"/api/v1/indicators/{code}/export.csv", params={"year": 2099})
    frame = pd.read_csv(io.BytesIO(response.content), sep=";", decimal=",", encoding="utf-8-sig", dtype=str)
    assert list(frame.columns) == LIST_HEADERS[code] and len(frame) > 0
    typed = pd.read_csv(io.BytesIO(response.content), sep=";", decimal=",", encoding="utf-8-sig")
    money_columns = [c for c in typed.columns if c.endswith("(R$)")]
    assert money_columns and all(typed[c].dtype.kind == "f" for c in money_columns), typed.dtypes
    assert typed["Posição"].dtype.kind == "i"
    assert not typed.filter(like="CNPJ").isna().all(axis=None) or code == "cota_compartilhada"
    assert not any(c.startswith("Unnamed") for c in typed.columns)


async def test_export_ignores_paging_and_applies_the_filters(client, world):
    _, rows = _csv(await client.get("/api/v1/indicators/concentracao_coletiva/export.csv",
                                    params={"year": 2099, "limit": 1, "offset": 1}))
    assert len(rows) == 2
    response = await client.get("/api/v1/indicators/autor_unico/export.csv",
                                params={"year": 2099, "house": "camara", "min_brl": 650000})
    _, rows = _csv(response)
    assert [r["Fornecedor"] for r in rows] == ["ZZTEST IND LOC LTDA"]
    # the filters are in the file name (short, ASCII) and in the LEIA-ME, never in the table
    assert re.fullmatch(r"cotagraph_autor-unico_camara_2099_min-650000_\d{4}-\d{2}-\d{2}\.csv", _filename(response))


# --- LEIA-ME (the provenance that used to be the `#` lines) ---------------------------------------------------

async def _readme(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    assert response.content.startswith(b"\xef\xbb\xbf")
    return response, response.content.decode("utf-8-sig")


async def test_every_list_readme_carries_the_provenance_and_the_disclaimer(client, world):
    for code in CODES:
        response, text_ = await _readme(client, f"/api/v1/indicators/{code}/leia-me.txt", year=2099)
        flat = re.sub(r"\s+", " ", text_)
        assert text_.startswith("﻿") is False and text_.startswith("COTAGRAPH · LEIA-ME")
        assert ind.INDICATORS[code].title in flat and f"({code})" in flat
        assert "REGRA" in text_ and ind.INDICATORS[code].formula in flat
        assert "Gerado em:" in text_ and "FONTES E DATAS DE CARGA" in text_ and "COMO ABRIR" in text_
        assert ind.DISCLAIMER_PT in flat
        assert all(len(line) <= 110 for line in text_.splitlines())
        assert _filename(response).endswith("_LEIA-ME.txt") and _filename(response).startswith("cotagraph_")
        for word in FORBIDDEN:                                          # neutral wording, but for the disclaimer
            assert word not in flat.replace(ind.DISCLAIMER_PT, "").lower(), (code, word)


async def test_readme_names_the_csv_it_belongs_to_and_its_filters(client, world):
    params = {"year": 2099, "house": "camara", "min_brl": 650000}
    csv_response = await client.get("/api/v1/indicators/autor_unico/export.csv", params=params)
    response, text_ = await _readme(client, "/api/v1/indicators/autor_unico/leia-me.txt", **params)
    assert _filename(response) == _filename(csv_response).replace(".csv", "_LEIA-ME.txt")
    assert f"Arquivo: {_filename(csv_response)}" in text_
    assert "Linhas de dados: 1" in text_
    assert "FILTROS" in text_ and "- Casa: Câmara" in text_ and "- Ano de pagamento: 2099" in text_
    assert "- Valor mínimo (valor do principal autor): R$ 650.000,00" in text_
    assert "legal_nature_group" not in text_ and "min_brl" not in text_
    _, none_ = await _readme(client, "/api/v1/indicators/concentracao_coletiva/leia-me.txt", year=2099)
    assert "- Ano de pagamento: 2099" in none_
    _, text_ = await _readme(client, "/api/v1/indicators/sobreposicao/leia-me.txt", uf="ba", legal_nature_group="for_profit")
    assert "- Natureza jurídica: Empresas (fins lucrativos)" in text_ and "- UF do fornecedor: BA" in text_
    unfiltered = (await _readme(client, "/api/v1/indicators/sobreposicao/leia-me.txt", year=0))[1]
    assert "Nenhum: todas as linhas do indicador." in unfiltered


async def test_sources_and_load_dates_come_from_dataset_partition(client, world):
    _, text_ = await _readme(client, "/api/v1/indicators/sobreposicao/leia-me.txt", year=2099)
    flat = re.sub(r"\s+", " ", text_.replace("\u00a0", " "))
    assert re.search(r"Portal da Transparência/CGU.*TEST-API-2099: carregada em 09/11/2098 12:00 UTC", flat)
    assert re.search(r"Câmara dos Deputados, cota parlamentar \(CEAP\) — TEST-API-2099: carregada em 08/11/2098 08:30 UTC", flat)
    assert re.search(r"Senado Federal, cota parlamentar \(CEAPS\) — TEST-API-2099: carregada em 08/11/2098 09:45 UTC", flat)
    assert re.search(r"Modelo de leitura do Cotagraph.*carregada em 10/11/2098 07:15 UTC", flat)
    # an amendment-only indicator names no quota source
    _, text_ = await _readme(client, "/api/v1/indicators/autor_unico/leia-me.txt", year=2099)
    assert "Portal da Transparência/CGU" in text_ and "cota parlamentar" not in text_


async def test_readme_errors_match_the_export(client, world):
    assert (await client.get("/api/v1/indicators/nope/leia-me.txt")).status_code == 404
    assert (await client.get("/api/v1/indicators/recorrencia/leia-me.txt", params={"year": "x"})).status_code == 422
    assert (await client.get("/api/v1/indicators/sobreposicao/leia-me.txt", params={"house": "camara"})).status_code == 422
    assert (await client.get("/api/v1/indicators/recorrencia/supplier_1.2000/leia-me.txt")).status_code == 404
    assert (await client.get("/api/v1/indicators/recorrencia/BAD KEY/leia-me.txt")).status_code == 422


def test_csv_cells_never_start_a_formula():
    from app.indicator_csv import csv_text

    assert csv_text("=1+1") == "'=1+1" and csv_text("+SUM(A1)") == "'+SUM(A1)"
    assert csv_text("-1") == "'-1" and csv_text("@x") == "'@x" and csv_text("\tx") == "'\tx"
    assert csv_text("ZZTEST") == "ZZTEST" and csv_text(None) == "" and csv_text("") == ""


def test_identifier_and_date_formats_are_spreadsheet_safe():
    from datetime import date, datetime, timezone

    from app import indicator_csv as c

    assert c.cnpj("00360305000104") == "00.360.305/0001-04" and c.cnpj(None) == "" and c.cnpj("123") == "123"
    assert c.amendment_code("202039270001") == "2020-3927-0001" and c.amendment_code("SI-0a1b2c3d") == "SI-0a1b2c3d"
    assert c.years([2020, 2021, 2022]) == "2020, 2021, 2022" and c.years(None) == "" and c.years([]) == ""
    assert c.day(date(2020, 6, 1)) == "01/06/2020" and c.month(date(2020, 6, 1)) == "06/2020"
    assert c.money(Decimal("1234.5")) == "1234,50" and c.money(None) == "" and c.pct(85.3) == "85,3"
    assert c.brl(Decimal("5000000")) == "R$ 5.000.000,00" and c.brl(650000) == "R$ 650.000,00"
    assert c.slug("Ministério da Saúde — Fundo Nacional") == "ministerio-da-saude-fundo-nacional"
    assert c.slug(None) == "" and len(c.slug("a" * 99, 10)) == 10
    # the file date is the Brazilian calendar day (a late-evening UTC time is still "today" in Brasília)
    assert c._today(datetime(2026, 11, 12, 1, 30, tzinfo=timezone.utc)) == "2026-11-11"


def test_enum_labels_are_complete_and_pt_br():
    from app import indicator_labels as lab
    from app.queries.indicators import AuthorKind, House, LegalNatureGroup, PaymentPath
    from typing import get_args

    assert set(lab.LEGAL_NATURE_GROUP_LABELS) == set(get_args(LegalNatureGroup))
    assert set(lab.AUTHOR_KIND_LABELS) == set(get_args(AuthorKind))
    assert set(lab.HOUSE_LABELS) == set(get_args(House))
    assert set(lab.PAYMENT_PATH_LABELS) == set(get_args(PaymentPath))
    assert lab.payment_path("direto") == "Pagamento direto" and lab.payment_path(None) == ""
    assert lab.legal_nature_group("for_profit") == "Empresas (fins lucrativos)" and lab.house("senado") == "Senado"
    assert lab.amendment_type("transferencia_especial") == "Individual · Transferência especial"
    assert lab.author_kind("relator") == "Relator-geral" and lab.evidence_kind("quota") == "Cota parlamentar"
    assert lab.house(None) == "" and lab.amendment_type("novo_tipo") == "novo_tipo"      # unknown codes pass through
    assert all(re.search(r"[A-Za-zÀ-ú]", v) and v == v.strip() for t in (
        lab.LEGAL_NATURE_GROUP_LABELS, lab.AUTHOR_KIND_LABELS, lab.HOUSE_LABELS, lab.AMENDMENT_TYPE_LABELS,
        lab.EVIDENCE_KIND_LABELS, lab.PAYMENT_PATH_LABELS) for v in t.values())


# --- evidence -------------------------------------------------------------------------------------------

async def _evidence(client, code, row_key):
    return _csv(await client.get(f"/api/v1/indicators/{code}/{row_key}/evidence.csv"))


async def _recount(sql, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


def _evidence_total(code, evidence) -> Decimal:
    if code in ("sobreposicao", "inicio_recente"):
        return sum(_num(r["Valor (R$)"]) for r in evidence)
    column = "Valor líquido (R$)" if code == "cota_compartilhada" else "Valor pago (R$)"
    return sum(_num(r[column]) for r in evidence)


@pytest.mark.parametrize("code", CODES)
async def test_evidence_adds_up_to_the_row_total(client, world, code):
    """Each sentinel row's evidence rows sum to the row's `total_brl` (the money the indicator measured)."""
    for row in await _rows(client, code):
        header, evidence = await _evidence(client, code, row["row_key"])
        assert header == EVIDENCE_HEADERS.get(code, EVIDENCE_AMENDMENT)
        assert not [h for h in header for word in INTERNAL_HEADER_WORDS if word in h.lower()]
        assert _evidence_total(code, evidence) == Decimal(str(row["total_brl"])), (code, row["row_key"])
        assert all(len(r["Identificador da linha na fonte"]) == 64 and r["Arquivo de origem"].startswith("TEST-")
                   for r in evidence)


@pytest.mark.parametrize("code", CODES)
async def test_every_evidence_file_loads_as_a_table_in_pandas(client, world, code):
    import pandas as pd

    for row in (await _rows(client, code))[:2]:
        response = await client.get(f"/api/v1/indicators/{code}/{row['row_key']}/evidence.csv")
        frame = pd.read_csv(io.BytesIO(response.content), sep=";", decimal=",", encoding="utf-8-sig", dtype={"CNPJ": str})
        assert list(frame.columns) == EVIDENCE_HEADERS.get(code, EVIDENCE_AMENDMENT) and len(frame) > 0
        value_column = [c for c in frame.columns if c.startswith("Valor")][0]
        assert frame[value_column].dtype.kind == "f"
        assert round(frame[value_column].sum(), 2) == round(float(row["total_brl"]), 2)


async def test_amendment_evidence_equals_an_independent_recount(client, world):
    row = next(r for r in await _rows(client, "autor_unico") if r["supplier"]["name"] == "ZZTEST IND CAP LTDA")
    _, evidence = await _evidence(client, "autor_unico", row["row_key"])
    sid = world.suppliers["cap"]
    expected = await _recount(
        "SELECT a.code, ap.type, to_char(ap.payment_month, 'MM/YYYY') AS month, ap.value_brl, ap.source_row_hash "
        "FROM amendment_payment ap JOIN amendment a ON a.id = ap.amendment_id "
        "WHERE ap.beneficiary_supplier_id = :s AND ap.payment_month >= '2099-01-01' AND ap.payment_month < '2100-01-01' "
        "ORDER BY ap.value_brl DESC, ap.source_row_hash", s=sid)
    assert len(evidence) == len(expected) == 2
    labels_ = {"finalidade_definida": "Individual · Finalidade definida"}
    assert {(e["Código da emenda"], e["Tipo de emenda"], e["Mês do pagamento"], _num(e["Valor pago (R$)"]),
             e["Identificador da linha na fonte"]) for e in evidence} == {
        (x["code"], labels_[x["type"]], x["month"], x["value_brl"], x["source_row_hash"]) for x in expected}
    assert all(e["Ano da emenda"] == "2099" for e in evidence)
    assert all(e["CNPJ do beneficiário"] == "99.907.005/0001-00" and e["Beneficiário"] == "ZZTEST IND CAP LTDA"
               for e in evidence)
    assert [_num(e["Valor pago (R$)"]) for e in evidence] == [Decimal("600000.00"), Decimal("100000.00")]   # by month


async def test_unresolved_authors_are_never_named_in_evidence(client, world):
    row = next(r for r in await _rows(client, "autor_unico") if r["supplier"]["name"] == "ZZTEST IND CAP LTDA")
    header, evidence = await _evidence(client, "autor_unico", row["row_key"])
    assert "Código SIOP do autor" not in header                          # the author's code is not a user column
    unresolved = [e for e in evidence if _num(e["Valor pago (R$)"]) == Decimal("100000.00")]
    assert len(unresolved) == 1 and unresolved[0]["Autor"] == "Autor não identificado"
    dep = [e for e in evidence if _num(e["Valor pago (R$)"]) == Decimal("600000.00")][0]
    assert dep["Autor"] == "ZZTEST IND AUTOR DEP"
    assert "9990701" not in "".join("".join(e.values()) for e in evidence)


async def test_masked_beneficiaries_are_never_named_in_evidence(client, world):
    [row] = await _rows(client, "concentracao_autor")
    _, evidence = await _evidence(client, "concentracao_autor", row["row_key"])
    assert len(evidence) == 4
    masked = [e for e in evidence if _num(e["Valor pago (R$)"]) == Decimal("1000000.00")]
    assert len(masked) == 1
    assert masked[0]["Beneficiário"] == "Pessoas físicas (agregado)" and masked[0]["CNPJ do beneficiário"] == ""
    assert "INDIV_X" not in "".join(e["Beneficiário"] for e in evidence)


async def test_evidence_lists_the_convenios_of_each_amendment(client, world):
    row = next(r for r in await _rows(client, "recorrencia") if r["supplier"]["name"] == "ZZTEST IND REC LTDA")
    _, evidence = await _evidence(client, "recorrencia", row["row_key"])
    assert len(evidence) == 3 and {e["Mês do pagamento"][3:] for e in evidence} == {"2097", "2098", "2099"}
    assert {e["Convênios"] for e in evidence} == {"999991, 99A992"}           # amendment 'dep', sorted
    row = next(r for r in await _rows(client, "autor_unico") if r["supplier"]["name"] == "ZZTEST IND LOC LTDA")
    _, evidence = await _evidence(client, "autor_unico", row["row_key"])
    assert {e["Convênios"] for e in evidence} == {"999991, 99A992"}


async def test_quota_evidence_names_the_holder_and_carries_provenance(client, world):
    [row] = await _rows(client, "cota_compartilhada")
    _, evidence = await _evidence(client, "cota_compartilhada", row["row_key"])
    assert {(e["Casa"], e["Parlamentar"], e["Mês da despesa"], _num(e["Valor líquido (R$)"])) for e in evidence} == {
        ("Câmara", "ZZTEST IND DEPUTADO", "03/2099", Decimal("60000.00")),
        ("Senado", "ZZTEST IND SENADORA BAHIA", "03/2099", Decimal("60000.00"))}
    assert all(e["Fornecedor"] == "ZZTEST IND CS LTDA" and e["CNPJ do fornecedor"] == "99.907.019/0001-00"
               for e in evidence)
    recount = await _recount("SELECT source_row_hash FROM quota_expense WHERE supplier_id = :s AND year = 2099",
                             s=world.suppliers["cs"])
    assert {e["Identificador da linha na fonte"] for e in evidence} == {r["source_row_hash"] for r in recount}


async def test_sobreposicao_evidence_mixes_amendment_and_quota_rows(client, world):
    [row] = await _rows(client, "sobreposicao")
    header, evidence = await _evidence(client, "sobreposicao", row["row_key"])
    assert header == EVIDENCE_BOTH
    assert sorted(e["Tipo de pagamento"] for e in evidence) == ["Cota parlamentar", "Cota parlamentar",
                                                                "Emenda parlamentar"]
    assert {e["Casa"] for e in evidence if e["Tipo de pagamento"] == "Cota parlamentar"} == {"Câmara", "Senado"}
    amendment = next(e for e in evidence if e["Tipo de pagamento"] == "Emenda parlamentar")
    assert amendment["Período (mm/aaaa)"] == "03/2099" and amendment["Autor ou parlamentar"] == "ZZTEST IND AUTOR DEP"
    quota = next(e for e in evidence if e["Casa"] == "Senado")
    assert quota["Código da emenda"] == "" and quota["Autor ou parlamentar"] == "ZZTEST IND SENADOR"


async def test_fora_da_uf_evidence_is_the_payments_outside_the_mandate_uf(client, world):
    row = next(r for r in await _rows(client, "fora_da_uf") if r["supplier"]["name"] == "ZZTEST IND XH LTDA")
    _, evidence = await _evidence(client, "fora_da_uf", row["row_key"])
    assert sorted(_num(e["Valor pago (R$)"]) for e in evidence) == [Decimal("300000.00"), Decimal("300000.00")]


async def test_evidence_filename_and_readme_carry_no_internal_id(client, world):
    row = next(r for r in await _rows(client, "recorrencia") if r["supplier"]["name"] == "ZZTEST IND REC LTDA")
    path = f"/api/v1/indicators/recorrencia/{row['row_key']}"
    response = await client.get(f"{path}/evidence.csv")
    name = _filename(response)
    assert re.fullmatch(r"cotagraph_evidencias_recorrencia_zztest-ind-deputado_zztest-ind-rec-ltda_\d{4}-\d{2}-\d{2}\.csv",
                        name), name
    assert row["row_key"] not in name and "person" not in name
    readme_response, readme = await _readme(client, f"{path}/leia-me.txt")
    assert _filename(readme_response) == name.replace(".csv", "_LEIA-ME.txt")
    assert f"Arquivo: {name}" in readme and "Linhas de dados: 3" in readme
    assert "Fornecedor ou beneficiário: ZZTEST IND REC LTDA" in readme and "Autor: ZZTEST IND DEPUTADO" in readme
    assert "Valor total do indicador nesta linha: R$ 600.000,00" in readme
    assert row["row_key"] not in readme
    assert re.sub(r"\s+", " ", readme).count(re.sub(r"\s+", " ", ind.DISCLAIMER_PT)) == 1


async def test_evidence_of_an_unknown_or_malformed_row_key(client, world):
    assert (await client.get("/api/v1/indicators/recorrencia/supplier_1.2000/evidence.csv")).status_code == 404
    assert (await client.get("/api/v1/indicators/recorrencia/BAD KEY/evidence.csv")).status_code == 422
    assert (await client.get(f"/api/v1/indicators/recorrencia/{'a' * 200}/evidence.csv")).status_code == 422
    # a key of another indicator is not this indicator's row
    other = (await _rows(client, "autor_unico"))[0]["row_key"]
    assert (await client.get(f"/api/v1/indicators/recorrencia/{other}/evidence.csv")).status_code == 404


# --- privacy --------------------------------------------------------------------------------------------

async def test_no_response_names_a_masked_individual_or_carries_a_cpf(client, world):
    blobs = [json.dumps(await _json(client, "/api/v1/indicators"), ensure_ascii=False)]
    for code in CODES:
        blobs.append(json.dumps(await _json(client, f"/api/v1/indicators/{code}", year=2099, limit=200),
                                ensure_ascii=False))
        for tail in ("export.csv", "leia-me.txt"):
            export = await client.get(f"/api/v1/indicators/{code}/{tail}", params={"year": 2099})
            blobs.append(export.content.decode("utf-8-sig"))
        for row in await _rows(client, code):
            for tail in ("evidence.csv", "leia-me.txt"):
                evidence = await client.get(f"/api/v1/indicators/{code}/{row['row_key']}/{tail}")
                blobs.append(evidence.content.decode("utf-8-sig"))
    everything = "\n".join(blobs)
    assert "INDIV_X" not in everything and "individual_aggregate" not in everything
    assert "AUTOR UNRES" not in everything
    assert "ZZTEST SOCIO" not in everything and "99070" + "1**" not in everything   # QSA members never appear
    assert not re.search(r"\*{3}\.?\d{3}", everything) and not re.search(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", everything)
