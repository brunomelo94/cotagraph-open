"""Migration 016 (ADR-024): the seven concentration / recurrence indicator materialised views and the
`legal_nature_group` function. Real PostgreSQL; the sentinel world of tests/indicator_world.py is seeded
on top of the base v2 world, so every view is asserted on exact sentinel rows (year 2099, sentinel
suppliers), never on real data."""
from decimal import Decimal

import pytest
from sqlalchemy import text

CODES = ("sobreposicao", "autor_unico", "concentracao_autor", "concentracao_coletiva", "cota_compartilhada",
         "fora_da_uf", "recorrencia")
SENTINEL_SUPPLIERS = "SELECT id FROM supplier WHERE cnpj LIKE '999%' OR natural_key LIKE '%ZZTEST%'"


async def _all(sql: str, **params):
    from app.dependencies import async_session
    async with async_session() as s:
        return (await s.execute(text(sql), params)).mappings().all()


async def _sentinel_rows(code: str, extra: str = "") -> list:
    return list(await _all(
        f"SELECT * FROM indicator_{code} WHERE supplier_id IN ({SENTINEL_SUPPLIERS}) {extra}"))


# --- structure ------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_indicator_views_are_materialised_views_with_a_unique_row_key():
    rows = await _all("SELECT relname, relkind::text AS k FROM pg_class WHERE relname LIKE 'indicator\\_%'")
    kinds = {r["relname"]: r["k"] for r in rows}
    for code in CODES:
        assert kinds.get(f"indicator_{code}") == "m", code
    indexes = {r["indexname"] for r in await _all("SELECT indexname FROM pg_indexes WHERE tablename LIKE 'indicator\\_%'")}
    for code in CODES:
        assert f"uq_indicator_{code}_row_key" in indexes, code


@pytest.mark.asyncio
async def test_every_view_has_the_common_columns():
    for code in CODES:
        cols = {r["column_name"] for r in await _all(
            "SELECT a.attname AS column_name FROM pg_attribute a WHERE a.attrelid = CAST(:rel AS regclass) "
            "AND a.attnum > 0 AND NOT a.attisdropped", rel=f"indicator_{code}")}
        assert {"row_key", "rank", "supplier_id", "legal_nature_group", "total_brl"} <= cols, (code, cols)


# --- legal_nature_group ---------------------------------------------------------------------------------

NATURES = [
    ("Sociedade Empresária Limitada", None, "for_profit"),
    ("Sociedade Anônima Fechada", None, "for_profit"),
    ("Sociedade Anônima Aberta", None, "for_profit"),
    ("Empresário (Individual)", None, "for_profit"),
    ("Sociedade Simples Limitada", None, "for_profit"),
    ("Consórcio de Sociedades", None, "for_profit"),
    ("Empresa Individual de Responsabilidade Limitada (de Natureza Empresária)", None, "for_profit"),
    ("Associação Privada", None, "nonprofit"),
    ("Fundação Privada", None, "nonprofit"),
    ("Organização Religiosa", None, "nonprofit"),
    ("Serviço Social Autônomo", None, "nonprofit"),
    ("Município", None, "public"),
    ("Estado ou Distrito Federal", None, "public"),
    ("Órgão Público do Poder Executivo Estadual ou do Distrito Federal", None, "public"),
    ("Autarquia Estadual ou do Distrito Federal", None, "public"),
    ("Autarquia Municipal", None, "public"),
    ("Fundação Pública de Direito Público Estadual ou do Distrito Federal", None, "public"),
    ("Fundo Público", None, "public"),
    ("Consórcio Público de Direito Público (Associação Pública)", None, "public"),
    ("União", None, "public"),
    ("  município  ", None, "public"),                        # trimmed and case/accent-insensitive
    ("Empresa Pública", None, "unknown"),                     # state-owned: neither named group
    ("Sociedade de Economia Mista", None, "unknown"),
    ("Cooperativa", None, "unknown"),
    ("Natureza que não existe", None, "unknown"),
    ("", None, "unknown"),
    (None, None, "unknown"),
    (None, "company", "unknown"),
    (None, "public_entity", "public"),                        # quota-only public entity: kind decides
    ("Associação Privada", "public_entity", "nonprofit"),     # a stated nature wins over the kind
]


@pytest.mark.asyncio
@pytest.mark.parametrize("nature,kind,expected", NATURES)
async def test_legal_nature_group(nature, kind, expected):
    got = (await _all("SELECT legal_nature_group(:n, :k) AS g", n=nature, k=kind))[0]["g"]
    assert got == expected


@pytest.mark.asyncio
async def test_legal_nature_group_defaults_the_kind_argument():
    assert (await _all("SELECT legal_nature_group('Município') AS g"))[0]["g"] == "public"


# --- sobreposicao -----------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sobreposicao_lists_only_the_supplier_over_every_threshold(iw):
    rows = await _sentinel_rows("sobreposicao")
    assert [r["supplier_id"] for r in rows] == [iw.suppliers["ov"]]
    r = rows[0]
    assert (r["amendment_brl"], r["quota_brl"], r["total_brl"]) == (Decimal("8000.00"), Decimal("7000.00"),
                                                                    Decimal("15000.00"))
    assert (r["quota_payer_count"], r["amendment_payer_count"], r["payer_count"]) == (2, 1, 2)
    assert (r["legal_nature_group"], r["supplier_uf"], list(r["years"])) == ("for_profit", "BA", [2099])
    assert r["row_key"] == f"supplier_{iw.suppliers['ov']}"


# --- autor_unico ------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_autor_unico_lists_for_profit_suppliers_paid_by_one_person(iw):
    rows = {r["supplier_id"]: r for r in await _sentinel_rows("autor_unico")}
    assert set(rows) == {iw.suppliers["cap"], iw.suppliers["loc"], iw.suppliers["xh"]}
    cap = rows[iw.suppliers["cap"]]
    assert (cap["year"], cap["person_id"], cap["total_brl"], cap["top_brl"], cap["share_pct"]) == (
        2099, iw.persons["dep"], Decimal("600000.00"), Decimal("600000.00"), Decimal("100.0"))
    assert (cap["legal_nature_group"], cap["supplier_uf"], cap["author_uf"], cap["party"], cap["house"]) == (
        "for_profit", "SP", "BA", "PX", "camara")
    assert rows[iw.suppliers["loc"]]["top_brl"] == Decimal("700000.00")
    # one person holding a deputy and a senator author counts once (300k + 300k = 100 %)
    xh = rows[iw.suppliers["xh"]]
    assert (xh["person_id"], xh["top_brl"], xh["share_pct"], xh["payer_count"]) == (
        iw.persons["cross"], Decimal("600000.00"), Decimal("100.0"), 1)
    # latest mandate of the person labels the row
    assert (xh["party"], xh["author_uf"], xh["house"]) == ("PY", "ES", "senado")


@pytest.mark.asyncio
async def test_autor_unico_ignores_collective_unresolved_nonprofit_and_split_funding(iw):
    listed = {r["supplier_id"] for r in await _sentinel_rows("autor_unico")}
    for key in ("col", "unres_sup", "ngo", "split", "rec", "rec_two", "ov"):
        assert iw.suppliers[key] not in listed, key


# --- concentracao_autor -----------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concentracao_autor_lists_the_person_with_one_large_beneficiary(iw):
    rows = await _sentinel_rows("concentracao_autor")
    assert [(r["person_id"], r["year"]) for r in rows] == [(iw.persons["sen"], 2099)]
    r = rows[0]
    assert r["supplier_id"] == iw.suppliers["fund"]
    assert (r["total_brl"], r["top_brl"], r["share_pct"], r["beneficiary_count"]) == (
        Decimal("9600000.00"), Decimal("6000000.00"), Decimal("62.5"), 3)
    assert (r["legal_nature_group"], r["supplier_uf"], r["author_uf"], r["party"], r["house"]) == (
        "public", "ES", "ES", "PY", "senado")


@pytest.mark.asyncio
async def test_concentracao_autor_never_ranks_an_individual_aggregate_as_top_beneficiary(iw):
    """The cross person moved R$ 8.6M, 98 % to the individual aggregate: excluded, so no row."""
    persons = {r["person_id"] for r in await _sentinel_rows("concentracao_autor")}
    assert iw.persons["cross"] not in persons


# --- concentracao_coletiva --------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concentracao_coletiva_lists_public_entities_funded_by_one_collective_author(iw):
    rows = {r["supplier_id"]: r for r in await _sentinel_rows("concentracao_coletiva")}
    assert set(rows) == {iw.suppliers["st"], iw.suppliers["st_com"]}
    st = rows[iw.suppliers["st"]]
    assert (st["year"], st["author_id"], st["author_kind"], st["author_uf"]) == (
        2099, iw.authors["bancada"], "bancada", "BA")
    assert (st["total_brl"], st["top_brl"], st["share_pct"], st["legal_nature_group"]) == (
        Decimal("6000000.00"), Decimal("6000000.00"), Decimal("100.0"), "public")
    com = rows[iw.suppliers["st_com"]]
    assert (com["author_id"], com["author_kind"], com["top_brl"]) == (
        iw.authors["comissao"], "comissao", Decimal("5000000.00"))
    assert st["rank"] == 1 and com["rank"] == 2           # by the top author's money, within the year


# --- cota_compartilhada -----------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cota_compartilhada_lists_companies_paid_by_same_uf_parliamentarians_of_both_houses(iw):
    rows = await _sentinel_rows("cota_compartilhada")
    assert [r["supplier_id"] for r in rows] == [iw.suppliers["cs"]]
    r = rows[0]
    assert (r["year"], r["payer_count"], r["total_brl"], r["author_uf"]) == (2099, 2, Decimal("120000.00"), "BA")
    assert list(r["houses"]) == ["camara", "senado"]
    assert sorted(r["person_ids"]) == sorted([iw.persons["dep"], iw.persons["senba"]])
    assert r["legal_nature_group"] == "unknown"           # quota-only suppliers carry no legal nature


# --- fora_da_uf -------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fora_da_uf_lists_for_profit_beneficiaries_outside_the_mandate_uf(iw):
    rows = {(r["person_id"], r["supplier_id"]): r for r in await _sentinel_rows("fora_da_uf")}
    assert set(rows) == {
        (iw.persons["dep"], iw.suppliers["cap"]),         # BA mandate -> SP company
        (iw.persons["sen"], iw.suppliers["split"]),       # ES mandate -> BA company
        (iw.persons["cross"], iw.suppliers["xh"]),        # SP deputy + ES senator amendments -> BA company
    }
    cap = rows[(iw.persons["dep"], iw.suppliers["cap"])]
    assert (cap["year"], cap["total_brl"], cap["author_uf"], cap["supplier_uf"], cap["legal_nature_group"]) == (
        2099, Decimal("600000.00"), "BA", "SP", "for_profit")
    cross = rows[(iw.persons["cross"], iw.suppliers["xh"])]
    assert cross["total_brl"] == Decimal("600000.00")      # both authors of the person, one row


@pytest.mark.asyncio
async def test_fora_da_uf_ignores_same_uf_nonprofit_and_public_beneficiaries(iw):
    keys = {r["supplier_id"] for r in await _sentinel_rows("fora_da_uf")}
    for key in ("loc", "rec", "ngo", "fund", "st_split", "ov", "unres_sup"):
        assert iw.suppliers[key] not in keys, key


# --- recorrencia ------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_recorrencia_lists_pairs_paid_in_three_years_or_more(iw):
    rows = {r["supplier_id"]: r for r in await _sentinel_rows("recorrencia")}
    assert set(rows) == {iw.suppliers["rec"], iw.suppliers["rec_col"]}
    person = rows[iw.suppliers["rec"]]
    assert (person["person_id"], person["author_id"], person["author_kind"]) == (iw.persons["dep"], None, "person")
    assert (person["total_brl"], person["year_count"], list(person["years"])) == (
        Decimal("600000.00"), 3, [2097, 2098, 2099])
    assert (person["party"], person["house"], person["legal_nature_group"]) == ("PX", "camara", "for_profit")
    collective = rows[iw.suppliers["rec_col"]]
    assert (collective["person_id"], collective["author_id"], collective["author_kind"]) == (
        None, iw.authors["bancada"], "bancada")
    assert collective["total_brl"] == Decimal("900000.00") and collective["author_uf"] == "BA"


# --- exclusions and invariants ----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_view_ever_names_masked_individuals_unidentified_or_the_payment_intermediary(iw):
    for code in CODES:
        bad = (await _all(
            f"SELECT count(*) AS n FROM indicator_{code} i JOIN supplier s ON s.id = i.supplier_id "
            "WHERE NOT supplier_graph_eligible(s.kind, s.cnpj)"))[0]["n"]
        assert bad == 0, code
    assert iw.suppliers["indiv_x"] not in {r["supplier_id"] for r in await _sentinel_rows("recorrencia")}


@pytest.mark.asyncio
async def test_unresolved_authors_are_never_a_payer_in_any_view(iw):
    for code in ("autor_unico", "concentracao_autor", "fora_da_uf", "recorrencia"):
        bad = (await _all(
            f"SELECT count(*) AS n FROM indicator_{code} i JOIN person p ON p.id = i.person_id "
            "WHERE NOT EXISTS (SELECT 1 FROM author au WHERE au.person_id = p.id)"))[0]["n"]
        assert bad == 0, code
    unres_rows = await _all(
        "SELECT count(*) AS n FROM indicator_recorrencia WHERE author_id = :a", a=iw.authors["unres"])
    assert unres_rows[0]["n"] == 0
    coletiva = await _all(
        "SELECT count(*) AS n FROM indicator_concentracao_coletiva WHERE author_kind NOT IN "
        "('bancada', 'comissao', 'relator')")
    assert coletiva[0]["n"] == 0


@pytest.mark.asyncio
async def test_row_keys_are_unique_and_ranks_start_at_one_per_partition(iw):
    for code in CODES:
        r = (await _all(f"SELECT count(*) AS n, count(DISTINCT row_key) AS k, count(*) FILTER (WHERE rank IS NULL) "
                        f"AS no_rank FROM indicator_{code}"))[0]
        assert r["n"] == r["k"] and r["no_rank"] == 0, code
    # per-year views rank within the year: every year that has rows has a rank 1
    for code in ("autor_unico", "concentracao_autor", "concentracao_coletiva", "cota_compartilhada", "fora_da_uf"):
        r = (await _all(
            f"SELECT count(DISTINCT year) AS years, count(DISTINCT year) FILTER (WHERE rank = 1) AS firsts "
            f"FROM indicator_{code}"))[0]
        assert r["years"] == r["firsts"], code
    ranks = [r["rank"] for r in await _all("SELECT rank FROM indicator_recorrencia ORDER BY rank")]
    assert ranks == list(range(1, len(ranks) + 1))
