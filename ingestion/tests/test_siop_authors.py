"""SIOP author codes -> author rows (ADR-018 rule 3 as amended by ADR-021; Controller ruling R2-2)."""
from datetime import date

from sqlalchemy import text

from tests.conftest import unknown_author_id
from tests.siop_fixtures import SENTINEL_AUTHOR_RULES, make_fixture_people

D = date(2099, 1, 1)


def test_code_ranges_classify_collectives_and_persons():
    from pipelines.siop_authors import classify_author_code
    cases = {"7102": "bancada", "7125": "bancada", "7128": "bancada", "5001": "comissao", "5049": "comissao",
             "6014": "comissao", "8100": "relator", "-99": "relator", "S/I": "unknown", "1048": "person",
             "4391": "person", "9219": "person", "ABC": "invalid"}
    assert {code: classify_author_code(code) for code in cases} == cases
    assert classify_author_code("999125", SENTINEL_AUTHOR_RULES) == "bancada"
    assert classify_author_code("-999", SENTINEL_AUTHOR_RULES) == "relator"
    assert classify_author_code("9991", SENTINEL_AUTHOR_RULES) == "person"


def test_bancada_uf_from_the_state_name():
    from pipelines.siop_authors import bancada_uf
    assert bancada_uf("BANCADA DE SAO PAULO") == "SP"
    assert bancada_uf("BANCADA DO MATO GROSSO DO SUL") == "MS"
    assert bancada_uf("BANCADA DO MATO GROSSO") == "MT"
    assert bancada_uf("BANCADA DA PARAÍBA") == "PB"
    assert bancada_uf("COMISSAO DE EDUCACAO - CE") is None


def test_ex_parlamentar_names_split_holder_and_successor():
    from pipelines.siop_authors import AuthorName, parse_author_name, siop_match_key
    full = "TIAGO DIMAS (EX-PARLAMENTAR LAZARO BOTELHO, NOS TERMOS ART. 78 LDO 2025 E DA MENSAGEM 95-CN, DE 06.11.25)"
    assert parse_author_name(full) == AuthorName("LAZARO BOTELHO", "TIAGO DIMAS")
    cut = "DR. FLAVIO (EX-PARLAMENTAR DELEGADO RAMAGEM, NOS TERMOS DA DECISAO ADPF 854, DE 03"
    assert parse_author_name(cut) == AuthorName("DELEGADO RAMAGEM", "DR. FLAVIO")
    assert parse_author_name("  SILAS   CAMARA ") == AuthorName("SILAS CAMARA", None)
    assert siop_match_key("DEP. ROSEANA SARNEY") == "ROSEANA SARNEY"
    assert siop_match_key("DR. HIRAN") == "DR HIRAN"


def test_observation_prefers_the_newest_plain_name():
    from pipelines.siop_authors import AuthorObservation, proposal_date
    obs = AuthorObservation("999505")
    obs.observe("COMISSAO DE EDUCACAO - CE", 2099, date(2099, 1, 1))
    obs.observe("COM. EDUCACAO", 2099, date(2099, 5, 1))
    assert obs.display_name() == "COM. EDUCACAO" and obs.years == {2099}
    ex = AuthorObservation("9994")
    ex.observe("ZZTEST ZETA (EX-PARLAMENTAR ZZTEST EPSILON, NOS TERMOS ART. 78)", 2099, date(2099, 6, 1))
    assert ex.display_name() == "ZZTEST EPSILON" and ex.names() == ["ZZTEST EPSILON"]
    ex.observe("ZZTEST EPSILON OLD", 2098, date(2098, 6, 1))
    assert ex.display_name() == "ZZTEST EPSILON OLD"      # a plain name beats successor rows
    assert proposal_date(2023) == date(2022, 11, 1)


def _index():
    from pipelines.siop_authors import PersonNameIndex
    people = [(1, "ZZTEST ALFA PRIMEIRO", "Zztest Alfa"), (2, "ZZTEST GAMA DELTA SILVA", "Zztest Gama Delta"),
              (3, "ZZTEST HOMONIMO", "Zztest Homonimo"), (4, "ZZTEST HOMONIMO", "Zztest Homonimo"),
              (5, "ZZTEST VELHO", "Zztest Velho")]
    mandates = [(11, 1, "camara", date(2019, 2, 1), date(2023, 1, 31), "ZZTEST ALFA"),
                (12, 1, "senado", date(2023, 2, 1), date(2031, 1, 31), "DR ALFA"),
                (21, 2, "senado", date(2019, 2, 1), date(2027, 1, 31), "ZZTEST GAMA"),
                (31, 3, "camara", date(2019, 2, 1), date(2023, 1, 31), None),
                (41, 4, "camara", date(2019, 2, 1), date(2023, 1, 31), None),
                (51, 5, "camara", date(2003, 2, 1), date(2007, 1, 31), None)]
    return PersonNameIndex(people, mandates)


def _obs(code, name, *years):
    from pipelines.siop_authors import AuthorObservation
    obs = AuthorObservation(code)
    for year in years:
        obs.observe(name, year, date(year, 6, 1))
    return obs


def test_name_and_window_pick_the_person_and_the_house():
    from pipelines.siop_authors import resolve_person_code
    index = _index()
    deputy = resolve_person_code(_obs("1", "ZZTEST ALFA", 2021, 2022, 2023), index)
    assert (deputy.person_id, deputy.house, deputy.confidence, deputy.method) == (1, "camara", "exact", "siop_name_window")
    senator = resolve_person_code(_obs("2", "DR. ALFA", 2024, 2025), index)   # mandate name, other house
    assert (senator.person_id, senator.house) == (1, "senado")
    tokens = resolve_person_code(_obs("3", "DEP. ZZTEST GAMA SILVA", 2024), index)
    assert (tokens.person_id, tokens.house, tokens.confidence, tokens.method) == (2, "senado", "token", "siop_name_tokens_window")
    # the mandate of an amendment is the SQL function mandate_for_amendment (backend tests/test_migration_012.py)


def test_ambiguity_and_misses_go_to_review():
    from pipelines.siop_authors import resolve_person_code
    index = _index()
    homonym = resolve_person_code(_obs("4", "ZZTEST HOMONIMO", 2021), index)
    assert (homonym.person_id, homonym.candidates, homonym.review_reason) == (None, (3, 4), "multiple_window_matches")
    old = resolve_person_code(_obs("5", "ZZTEST VELHO", 2021), index)
    assert (old.person_id, old.candidates, old.review_reason) == (None, (5,), "name_match_outside_window")
    nobody = resolve_person_code(_obs("6", "ZZTEST NINGUEM", 2021), index)
    assert (nobody.person_id, nobody.review_reason) == (None, "no_name_match")
    linked = resolve_person_code(_obs("7", "ANY NAME", 2021), index, linked_person=3)
    assert (linked.person_id, linked.house, linked.method) == (3, "camara", "siop_identity")


def _observations(*rows):
    from pipelines.siop_authors import AuthorObservation
    out = {}
    for code, name in rows:
        out.setdefault(code, AuthorObservation(code)).observe(name, 2099, D)
    return out


FIXTURE_AUTHORS = (("9991", "ZZTEST ALFA"), ("9992", "DEP. ZZTEST GAMA SILVA"), ("9993", "ZZTEST HOMONIMO"),
                   ("9994", "ZZTEST EPSILON"), ("999125", "BANCADA DE SAO PAULO"), ("999505", "COM. EDUCACAO"),
                   ("999810", "RELATOR GERAL"), ("-999", "RELATOR GERAL"), ("S/I", "Sem informação"))


def _authors(conn):
    return {r.siop_code: r for r in conn.execute(text(
        "SELECT siop_code, id, kind, person_id, house, display_name, uf FROM author "
        "WHERE siop_code LIKE '999%' OR siop_code LIKE '-999%' OR siop_code = 'S/I'"))}


def test_upsert_authors_links_people_and_opens_reviews(v2_engine):
    from pipelines.siop_authors import upsert_authors
    people = make_fixture_people(v2_engine)
    unknown_id = unknown_author_id(v2_engine)
    with v2_engine.begin() as conn:
        ids, result = upsert_authors(conn, _observations(*FIXTURE_AUTHORS), SENTINEL_AUTHOR_RULES)
        authors = _authors(conn)
        links = dict(conn.execute(text(
            "SELECT source_id, confidence || '/' || method FROM person_identity "
            "WHERE source = 'siop' AND source_id LIKE '999%'")).all())
        review = conn.execute(text(
            "SELECT candidate_person_ids, reason FROM identity_review WHERE source = 'siop' AND source_id = '9993' "
            "AND status = 'open'")).one()
    assert ids == {code: authors[code].id for code, _ in FIXTURE_AUTHORS} and ids["S/I"] == unknown_id
    got = {c: (a.kind, a.person_id, a.house, a.uf) for c, a in authors.items()}
    assert got == {
        "9991": ("deputy", people["ALFA"], "camara", None),
        "9992": ("senator", people["GAMA"], "senado", None),
        "9993": ("person_unresolved", None, None, None),
        "9994": ("deputy", people["EPSILON"], "camara", None),
        "999125": ("bancada", None, None, "SP"),
        "999505": ("comissao", None, None, None),
        "999810": ("relator", None, None, None),
        "-999": ("relator", None, None, None),
        "S/I": ("unknown", None, None, None),
    }
    assert authors["S/I"].display_name == "SEM INFORMAÇÃO" and authors["9992"].display_name == "DEP. ZZTEST GAMA SILVA"
    assert links == {"9991": "exact/siop_name_window", "9992": "token/siop_name_tokens_window",
                     "9994": "exact/siop_name_window"}
    assert sorted(review.candidate_person_ids) == sorted([people["HOMONIMO1"], people["HOMONIMO2"]])
    assert review.reason == "multiple_window_matches"
    assert result.as_stats()["kind_deputy"] == 2 and result.reviews_opened == 1
    assert result.as_stats()["suspect_collective_names"] == 0


def test_rerun_is_idempotent_and_a_manual_link_resolves_the_review(v2_engine):
    from pipelines.siop_authors import upsert_authors
    people = make_fixture_people(v2_engine)
    observations = _observations(*FIXTURE_AUTHORS)
    with v2_engine.begin() as conn:
        first, _ = upsert_authors(conn, observations, SENTINEL_AUTHOR_RULES)
    with v2_engine.begin() as conn:
        second, again = upsert_authors(conn, observations, SENTINEL_AUTHOR_RULES)
    assert first == second and again.reviews_opened == 0
    with v2_engine.begin() as conn:   # an operator decides the homonym case
        conn.execute(text("INSERT INTO person_identity (person_id, source, source_id, confidence, method) "
                          "VALUES (:p, 'siop', '9993', 'manual', 'operator')"), {"p": people["HOMONIMO2"]})
    with v2_engine.begin() as conn:
        _, third = upsert_authors(conn, observations, SENTINEL_AUTHOR_RULES)
        author = _authors(conn)["9993"]
        status = conn.execute(text("SELECT status, note FROM identity_review WHERE source_id = '9993'")).one()
    assert (author.kind, author.person_id, author.house) == ("deputy", people["HOMONIMO2"], "camara")
    assert third.reviews_auto_resolved == 1 and status == ("resolved", "auto: siop_identity")


def test_write_authors_logs_the_run(v2_engine):
    from pipelines.siop_authors import write_authors
    make_fixture_people(v2_engine)
    ids, result = write_authors(v2_engine, _observations(*FIXTURE_AUTHORS), partition_key="TEST-authors",
                                rules=SENTINEL_AUTHOR_RULES, profile="pix")
    assert result.ok and len(ids) == 9 and (result.source_rows, result.persisted_rows) == (9, 9)
    with v2_engine.connect() as conn:
        row = conn.execute(text("SELECT source, status, profile, stats FROM dataset_partition "
                                "WHERE partition_key = 'TEST-authors'")).one()
    assert (row.source, row.status, row.profile, row.stats["codes"]) == ("siop_authors", "ok", "pix", 9)


def test_invalid_code_fails_and_nothing_is_written(v2_engine):
    from pipelines.siop_authors import write_authors
    ids, result = write_authors(v2_engine, _observations(("999X", "ZZTEST")), partition_key="TEST-authors-bad",
                                rules=SENTINEL_AUTHOR_RULES)
    assert ids == {} and result.status == "error" and "999X" in result.error
