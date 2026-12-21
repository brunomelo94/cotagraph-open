from datetime import date

from sqlalchemy import text

from tests.conftest import make_sentinel_person
from pipelines.normalize import cpf_hash

B1 = date(1900, 1, 1)


def _sp(source, source_id, civil, birth=B1, raw_cpf=None, mandates=()):
    from pipelines.identity_resolution import SourcePerson
    return SourcePerson(source, source_id, civil, civil.title(), birth, cpf_hash(raw_cpf) if raw_cpf else None, tuple(mandates))


def _index(*people):
    from pipelines.identity_resolution import KnownPerson, PersonIndex
    return PersonIndex(KnownPerson(p[0], p[1], p[2], cpf_hash(p[3]) if len(p) > 3 and p[3] else None) for p in people)


# ---- pure rules (no DB) ----

def test_cpf_wins():
    idx = _index((1, "ZZTEST A", B1, "99900000011"))
    r = idx.resolve(_sp("camara", "9990009", "ZZTEST OTHER NAME", date(1901, 1, 1), "99900000011"))
    assert (r.person_id, r.confidence, r.method) == (1, "exact", "cpf")


def test_exact_civil_name_and_birth_is_accent_insensitive():
    idx = _index((1, "JOSE ANTONIO DA SILVA", B1, "99900000011"))
    r = idx.resolve(_sp("senado", "9990101", "José Antônio da Silva"))
    assert (r.person_id, r.confidence, r.method) == (1, "exact", "civil_name_birth")


def test_token_match_needs_the_same_birth_date():
    idx = _index((1, "MARIA OSMARINA MARINA SILVA VAZ DE LIMA", B1, None))
    hit = idx.resolve(_sp("senado", "9990102", "Maria Osmarina Marina da Silva Vaz de Lima"))
    assert (hit.person_id, hit.confidence, hit.method) == (1, "token", "civil_name_tokens_birth")
    miss = idx.resolve(_sp("senado", "9990103", "Maria Osmarina Marina da Silva Vaz de Lima", date(1950, 1, 1)))
    assert miss.person_id is None and miss.review_reason is None


def test_same_name_other_birth_is_a_new_person_without_review():
    idx = _index((1, "ALVARO DIAS", date(1944, 12, 7), None))
    r = idx.resolve(_sp("camara", "9990004", "Álvaro Costa Dias", date(1959, 1, 1), "99900000044"))
    assert r.person_id is None and r.review_reason is None


def test_multiple_exact_candidates_go_to_review():
    idx = _index((1, "ZZTEST ECO ESTEVES", B1, "99900000055"), (2, "ZZTEST ECO ESTEVES", B1, "99900000056"))
    r = idx.resolve(_sp("senado", "9990105", "Zztest Eco Esteves"))
    assert r.person_id is None and r.candidates == (1, 2) and r.review_reason == "multiple_exact_matches"


def test_name_without_birth_date_goes_to_review():
    idx = _index((1, "ZZTEST SUPLENTE", B1, None))
    r = idx.resolve(_sp("senado", "9990106", "Zztest Suplente", None))
    assert r.person_id is None and r.review_reason == "name_match_without_birth_date"


def test_a_different_cpf_is_never_merged():
    idx = _index((1, "ZZTEST HOMONIMO", B1, "99900000011"))
    r = idx.resolve(_sp("camara", "9990007", "Zztest Homonimo", B1, "99900000077"))
    assert r.person_id is None


# ---- database behaviour ----

def _identity(engine, source, source_id):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT person_id, confidence, method FROM person_identity WHERE source = :s AND source_id = :i"
        ), {"s": source, "i": source_id}).one()


def test_upsert_creates_links_and_is_idempotent(v2_engine):
    from pipelines.identity_resolution import MandateIn, upsert_people
    m57 = MandateIn("camara", "9990001", 57, date(2023, 2, 1), date(2027, 1, 31), "PXA", "AC")
    camara = _sp("camara", "9990001", "Zztest Alfa Ávila da Silva", B1, "99900000011", [m57])
    senado = _sp("senado", "9990101", "ZZTEST ALFA AVILA DA SILVA", B1, None,
                 [MandateIn("senado", "9990101", 57, date(2023, 2, 1), None, "PXB", "AC", "99901")])
    with v2_engine.begin() as conn:
        first = upsert_people(conn, [camara, senado])
    assert (first.persons_created, first.linked["civil_name_birth"], first.mandates) == (1, 1, 2)
    assert _identity(v2_engine, "camara", "9990001")[0] == _identity(v2_engine, "senado", "9990101")[0]
    with v2_engine.begin() as conn:
        second = upsert_people(conn, [camara, senado])
    assert (second.existing, second.persons_created) == (2, 0)


def test_order_independent_camara_after_senado_fills_cpf(v2_engine):
    from pipelines.identity_resolution import upsert_people
    with v2_engine.begin() as conn:
        upsert_people(conn, [_sp("senado", "9990101", "Zztest Alfa", B1)])
        upsert_people(conn, [_sp("camara", "9990001", "ZZTEST ALFA", B1, "99900000011")])
    person_id = _identity(v2_engine, "senado", "9990101")[0]
    assert _identity(v2_engine, "camara", "9990001") == (person_id, "exact", "civil_name_birth")
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT cpf_hash FROM person WHERE id = :p"), {"p": person_id}).scalar_one() == cpf_hash("99900000011")


def test_ambiguity_opens_one_review_and_creates_a_new_person(v2_engine):
    from pipelines.identity_resolution import upsert_people
    a = make_sentinel_person(v2_engine, "ZZTEST ECO ESTEVES", date(1900, 1, 5), cpf_hash("99900000055"))
    b = make_sentinel_person(v2_engine, "ZZTEST ECO ESTEVES", date(1900, 1, 5), cpf_hash("99900000056"))
    record = _sp("senado", "9990105", "Zztest Eco Esteves", date(1900, 1, 5))
    with v2_engine.begin() as conn:
        result = upsert_people(conn, [record])
        upsert_people(conn, [record])
    assert result.reviews_opened == 1
    person_id = _identity(v2_engine, "senado", "9990105")[0]
    assert person_id not in (a, b)
    with v2_engine.connect() as conn:
        reviews = conn.execute(text(
            "SELECT candidate_person_ids, reason, status FROM identity_review WHERE source_id = '9990105'"
        )).all()
    assert reviews == [([a, b], "multiple_exact_matches", "open")]


def test_manual_links_survive_reloads(v2_engine):
    from pipelines.identity_resolution import upsert_people
    target = make_sentinel_person(v2_engine, "ZZTEST MANUAL TARGET", date(1900, 1, 9))
    record = _sp("senado", "9990109", "Zztest Manual Origem", date(1900, 1, 8))
    with v2_engine.begin() as conn:
        upsert_people(conn, [record])
        conn.execute(text("UPDATE person_identity SET person_id = :t, confidence = 'manual', method = 'manual' "
                          "WHERE source = 'senado' AND source_id = '9990109'"), {"t": target})
        upsert_people(conn, [record])
    assert _identity(v2_engine, "senado", "9990109") == (target, "manual", "manual")


def test_write_identity_logs_a_reconciled_partition(v2_engine):
    from pipelines.identity_resolution import write_identity
    result = write_identity(v2_engine, "senado_identity", "TEST-identity",
                            [_sp("senado", "9990101", "Zztest Alfa"), _sp("senado", "9990102", "Zztest Beta")],
                            extra_stats={"skipped_never_exercised": 3})
    assert result.ok and (result.source_rows, result.persisted_rows) == (2, 2)
    assert result.stats["persons_created"] == 2 and result.stats["skipped_never_exercised"] == 3


def test_fill_person_gaps_does_not_set_cpf_hash_if_another_person_holds_it(v2_engine):
    from pipelines.identity_resolution import upsert_people
    a = make_sentinel_person(v2_engine, "ZZTEST ALFA", B1, cpf_hash("99900000011"))
    b = make_sentinel_person(v2_engine, "ZZTEST ALFA NO CPF", B1, None)
    with v2_engine.begin() as conn:
        conn.execute(text("INSERT INTO person_identity (person_id, source, source_id, confidence, method) "
                          "VALUES (:p, 'senado', '9990102', 'manual', 'manual')"), {"p": b})
    with v2_engine.begin() as conn:
        upsert_people(conn, [_sp("senado", "9990102", "ZZTEST ALFA NO CPF", B1, "99900000011")])
    with v2_engine.connect() as conn:
        cpf_b = conn.execute(text("SELECT cpf_hash FROM person WHERE id = :p"), {"p": b}).scalar_one()
    assert cpf_b is None


def test_upsert_people_fills_rotates_and_preserves_cpf_mask_hash(v2_engine):
    from pipelines.identity_resolution import SourcePerson, upsert_people

    mask_v1 = "1" * 64
    mask_v2 = "2" * 64
    sp_sen = SourcePerson("senado", "9990120", "Zztest Cross Mask", "Zztest Cross", B1, None)
    sp_cam_v1 = SourcePerson("camara", "9990020", "ZZTEST CROSS MASK", "Zztest Cross", B1,
                             cpf_hash("99941827355"), cpf_mask_hash=mask_v1)
    sp_cam_v2 = SourcePerson("camara", "9990020", "ZZTEST CROSS MASK", "Zztest Cross", B1,
                             cpf_hash("99941827355"), cpf_mask_hash=mask_v2)

    with v2_engine.begin() as conn:
        upsert_people(conn, [sp_sen])
        upsert_people(conn, [sp_cam_v1])
    person_id = _identity(v2_engine, "senado", "9990120")[0]
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT cpf_mask_hash FROM person WHERE id = :p"), {"p": person_id}).scalar_one() == mask_v1

    # Senado reload (cpf_mask_hash=None) must preserve existing hash
    with v2_engine.begin() as conn:
        upsert_people(conn, [sp_sen])
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT cpf_mask_hash FROM person WHERE id = :p"), {"p": person_id}).scalar_one() == mask_v1

    # Key rotation (new non-null cpf_mask_hash) updates existing person
    with v2_engine.begin() as conn:
        upsert_people(conn, [sp_cam_v2])
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT cpf_mask_hash FROM person WHERE id = :p"), {"p": person_id}).scalar_one() == mask_v2


def test_multiple_token_matches_goes_to_review(v2_engine):
    from pipelines.identity_resolution import upsert_people
    a = make_sentinel_person(v2_engine, "ZZTEST GAMA SILVA", B1, cpf_hash("99900000033"))
    b = make_sentinel_person(v2_engine, "ZZTEST GAMA SILVA", B1, cpf_hash("99900000044"))
    with v2_engine.begin() as conn:
        result = upsert_people(conn, [_sp("senado", "9990103", "Zztest Gama da Silva", B1)])
    assert result.reviews_opened == 1
    with v2_engine.connect() as conn:
        reviews = conn.execute(text(
            "SELECT candidate_person_ids, reason, status FROM identity_review WHERE source_id = '9990103'"
        )).all()
    assert reviews == [([a, b], "multiple_token_matches", "open")]


def test_write_identity_failing_logs_error_status_and_rolls_back(v2_engine):
    from pipelines.identity_resolution import write_identity
    from pipelines.partition_load import ReconciliationError
    result = write_identity(v2_engine, "senado_identity", "TEST-error",
                            [_sp("senado", "9990101", "Zztest Alfa"), _sp("senado", "9990101", "Zztest Alfa")])
    assert not result.ok
    assert "identity records must be unique" in result.error
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM person_identity WHERE source_id = '9990101'")).scalar() == 0
        logged = conn.execute(text("SELECT status FROM dataset_partition WHERE partition_key = 'TEST-error'")).scalar_one()
        assert logged == "error"
