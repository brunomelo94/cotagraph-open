from datetime import date

from sqlalchemy import text

from tests.conftest import FixtureHttp, make_sentinel_person
from tests.identity_routes import CAMARA_ROUTES, SENADO_ROUTES
from pipelines.normalize import cpf_hash


def test_as_list_and_never_exercised_mandates():
    from pipelines.senado_identity_loader import as_list, build_mandate
    assert as_list(None) == [] and as_list({"a": 1}) == [{"a": 1}] and as_list([1]) == [1]
    assert build_mandate("9990104", {"CodigoMandato": "1", "PrimeiraLegislaturaDoMandato": {"NumeroLegislatura": "57"}}) is None


def test_build_mandate_period_and_latest_party():
    from pipelines.senado_identity_loader import build_mandate
    raw = {"CodigoMandato": "7", "UfParlamentar": "AC", "PrimeiraLegislaturaDoMandato": {"NumeroLegislatura": "56"},
           "Exercicios": {"Exercicio": [{"DataInicio": "2019-02-01", "DataFim": "2020-01-31"},
                                        {"DataInicio": "2021-02-01", "DataFim": "2022-06-30"}]},
           "Partidos": {"Partido": [{"Sigla": "OLD", "DataFiliacao": "2010-01-01"}, {"Sigla": "NEW", "DataFiliacao": "2021-01-01"}]}}
    m = build_mandate("9990110", raw)
    assert (m.house, m.legislature, m.start_date, m.end_date, m.party, m.uf, m.source_mandate_id) == (
        "senado", 56, date(2019, 2, 1), date(2022, 6, 30), "NEW", "AC", "7")


def _person_of(engine, source, source_id):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT person_id, confidence, method FROM person_identity WHERE source = :s AND source_id = :i"
        ), {"s": source, "i": source_id}).one_or_none()


def test_senado_load_links_across_houses(v2_engine):
    from pipelines.camara_identity_loader import load_camara_identity
    from pipelines.senado_identity_loader import load_senado_identity
    assert load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57), partition_key="TEST-camara").ok
    homonym_a = make_sentinel_person(v2_engine, "ZZTEST ECO ESTEVES", date(1900, 1, 5), cpf_hash("99900000055"))
    homonym_b = make_sentinel_person(v2_engine, "ZZTEST ECO ESTEVES", date(1900, 1, 5), cpf_hash("99900000056"))

    result = load_senado_identity(v2_engine, FixtureHttp(SENADO_ROUTES), (57,), partition_key="TEST-senado")

    assert result.ok, result.error
    assert (result.stats["codes_listed"], result.stats["skipped_never_exercised"], result.source_rows) == (5, 1, 4)
    alfa_camara = _person_of(v2_engine, "camara", "9990001")[0]
    beta_camara = _person_of(v2_engine, "camara", "9990002")[0]
    assert _person_of(v2_engine, "senado", "9990101") == (alfa_camara, "exact", "civil_name_birth")
    assert _person_of(v2_engine, "senado", "9990102") == (beta_camara, "token", "civil_name_tokens_birth")
    assert _person_of(v2_engine, "senado", "9990103")[2] == "source_record"
    assert _person_of(v2_engine, "senado", "9990104") is None
    assert _person_of(v2_engine, "senado", "9990105")[0] not in (homonym_a, homonym_b)
    with v2_engine.connect() as conn:
        review = conn.execute(text(
            "SELECT candidate_person_ids, reason FROM identity_review WHERE source = 'senado' AND source_id = '9990105'"
        )).one()
        mandate = conn.execute(text(
            "SELECT legislature, start_date, end_date, party, uf FROM mandate "
            "WHERE house = 'senado' AND house_member_id = '9990101'"
        )).one()
    assert tuple(review) == ([homonym_a, homonym_b], "multiple_exact_matches")
    assert tuple(mandate) == (57, date(2023, 2, 1), None, "PXD", "AC")


def test_senado_photo_url_is_stored_on_the_senado_identity_and_upgraded_to_https(v2_engine):
    from pipelines.senado_identity_loader import load_senado_identity
    assert load_senado_identity(v2_engine, FixtureHttp(SENADO_ROUTES), (57,), partition_key="TEST-senado").ok
    with v2_engine.connect() as conn:
        rows = dict(conn.execute(text(
            "SELECT source_id, photo_url FROM person_identity WHERE source = 'senado' AND source_id LIKE '99901%'"
        )).all())
    assert rows["9990101"] == "https://www.senado.leg.br/senadores/img/fotos-oficiais/senador9990101.jpg"
    assert rows["9990102"] is None
