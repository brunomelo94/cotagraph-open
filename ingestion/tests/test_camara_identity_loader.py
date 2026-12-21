import json
import re
from datetime import date

import httpx
from sqlalchemy import text

from pipelines.camara_identity_loader import build_people, fetch_deputy_detail, redact_deputy_detail
from pipelines.http_cache import CachedHttp
from pipelines.normalize import cpf_hash
from tests.conftest import FIXTURES, FixtureHttp
from tests.identity_routes import CAMARA_ROUTES


def test_build_people_one_mandate_per_legislature_last_list_row_wins():
    raw = json.loads((FIXTURES / "camara" / "deputies.json").read_text(encoding="utf-8"))
    members = {56: raw["lists"]["56"]["dados"], 57: raw["lists"]["57p1"]["dados"] + raw["lists"]["57p2"]["dados"]}
    details = {int(k): redact_deputy_detail({"dados": v["dados"]})["dados"] for k, v in raw["details"].items()}
    people = {p.source_id: p for p in build_people(members, details)}
    alfa, beta = people["9990001"], people["9990002"]
    assert (alfa.civil_name, alfa.display_name, alfa.birth_date, alfa.cpf_hash) == (
        "Zztest Alfa Ávila da Silva", "Zztest Alfa", date(1900, 1, 1), cpf_hash("99900000011"))
    assert [(m.legislature, m.party, m.start_date, m.end_date) for m in alfa.mandates] == [
        (56, "PXA", date(2019, 2, 1), date(2023, 1, 31)), (57, "PXB", date(2023, 2, 1), date(2027, 1, 31))]
    assert [m.party for m in beta.mandates] == ["PXC"]


def test_redact_deputy_detail_does_not_mutate_input():
    original = {"dados": {"id": 9990001, "cpf": "99900000011"}}
    redacted = redact_deputy_detail(original)
    assert original == {"dados": {"id": 9990001, "cpf": "99900000011"}}
    assert redacted == {"dados": {"id": 9990001, "cpf_hash": cpf_hash("99900000011")}}


def test_real_fetch_path_never_caches_a_raw_cpf(tmp_path):
    payload = {"dados": {"id": 9990001, "nomeCivil": "Zztest Alfa", "cpf": "99900000099",
                         "dataNascimento": "1900-01-01"}}
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
    http = CachedHttp(client, cache_dir=tmp_path, sleep=lambda _: None, clock=lambda: 0.0)

    detail = fetch_deputy_detail(http, 9990001)

    cached = list(tmp_path.glob("*.json"))
    assert len(cached) == 1
    content = cached[0].read_text(encoding="utf-8")
    assert not re.search(r"\b\d{11}\b", content)
    assert cpf_hash("99900000099") in content
    assert detail["cpf_hash"] == cpf_hash("99900000099") and "cpf" not in detail


def test_load_creates_people_identities_and_mandates_and_is_idempotent(v2_engine):
    from pipelines.camara_identity_loader import load_camara_identity
    http = FixtureHttp(CAMARA_ROUTES)
    first = load_camara_identity(v2_engine, http, (56, 57), partition_key="TEST-camara")
    assert first.ok, first.error
    assert (first.source_rows, first.persisted_rows, first.stats["persons_created"]) == (3, 3, 3)
    assert first.stats["mandates"] == 4
    with v2_engine.connect() as conn:
        row = conn.execute(text(
            "SELECT p.civil_name_norm, p.cpf_hash, count(m.id) FROM person p "
            "JOIN person_identity i ON i.person_id = p.id AND i.source = 'camara' AND i.source_id = '9990001' "
            "JOIN mandate m ON m.person_id = p.id GROUP BY p.id"
        )).one()
    assert tuple(row) == ("ZZTEST ALFA AVILA DA SILVA", cpf_hash("99900000011"), 2)
    second = load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57), partition_key="TEST-camara")
    assert (second.stats["existing"], second.stats["persons_created"]) == (3, 0)


def test_build_people_photo_url_detail_first_then_latest_list_row_https_only():
    raw = json.loads((FIXTURES / "camara" / "deputies.json").read_text(encoding="utf-8"))
    members = {56: raw["lists"]["56"]["dados"], 57: raw["lists"]["57p1"]["dados"] + raw["lists"]["57p2"]["dados"]}
    details = {int(k): redact_deputy_detail({"dados": v["dados"]})["dados"] for k, v in raw["details"].items()}
    people = {p.source_id: p for p in build_people(members, details)}
    # detail ultimoStatus.urlFoto wins; the list row is the fallback (and http is upgraded); none -> None
    assert people["9990001"].photo_url == "https://www.camara.leg.br/internet/deputado/bandep/9990001.jpg"
    assert people["9990002"].photo_url == "https://www.camara.leg.br/internet/deputado/bandep/9990002.jpg"
    assert people["9990003"].photo_url is None


def test_load_stores_photo_url_per_identity_and_refreshes_it_on_reload(v2_engine):
    from pipelines.camara_identity_loader import load_camara_identity
    assert load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57), partition_key="TEST-camara").ok
    query = "SELECT source_id, photo_url FROM person_identity WHERE source = 'camara' ORDER BY source_id"
    with v2_engine.connect() as conn:
        rows = {sid: url for sid, url in conn.execute(text(query)) if sid.startswith("99900")}
    assert rows == {
        "9990001": "https://www.camara.leg.br/internet/deputado/bandep/9990001.jpg",
        "9990002": "https://www.camara.leg.br/internet/deputado/bandep/9990002.jpg",
        "9990003": None,
    }
    # a reload keeps the identity (the person link never moves) but refreshes the stored photo
    with v2_engine.begin() as conn:
        conn.execute(text("UPDATE person_identity SET photo_url = 'https://www.camara.leg.br/old.jpg' "
                          "WHERE source = 'camara' AND source_id = '9990001'"))
        conn.execute(text("UPDATE person_identity SET photo_url = 'https://www.camara.leg.br/gone.jpg' "
                          "WHERE source = 'camara' AND source_id = '9990003'"))
    again = load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57), partition_key="TEST-camara")
    assert again.ok and again.stats["existing"] == 3
    with v2_engine.connect() as conn:
        refreshed = {sid: url for sid, url in conn.execute(text(query)) if sid.startswith("99900")}
    assert refreshed == rows


def test_redact_deputy_detail_with_hmac_key_hashes_middle_digits_and_never_caches_digits(tmp_path, capsys, caplog):
    import logging
    from pipelines.cpf_mask import cpf_mask_hash_from_cpf

    key = b"synthetic-camara-loader-key-0001"
    raw_cpf = "99941827355"
    middle = "418273"
    payload = {"dados": {"id": 9990001, "nomeCivil": "Zztest Alfa Ávila", "cpf": raw_cpf,
                         "dataNascimento": "1900-01-01"}}
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
    http = CachedHttp(client, cache_dir=tmp_path, sleep=lambda _: None, clock=lambda: 0.0)

    with caplog.at_level(logging.DEBUG):
        detail = fetch_deputy_detail(http, 9990001, hmac_key=key)

    expected_mask_hash = cpf_mask_hash_from_cpf(raw_cpf, "Zztest Alfa Ávila", key)
    assert detail["cpf_mask_hash"] == expected_mask_hash
    assert detail["cpf_hash"] == cpf_hash(raw_cpf)
    assert "cpf" not in detail

    cached = list(tmp_path.glob("*.json"))
    assert len(cached) == 1
    content = cached[0].read_text(encoding="utf-8")
    assert raw_cpf not in content
    assert middle not in content
    assert expected_mask_hash in content

    captured = capsys.readouterr()
    for forbidden in (raw_cpf, middle, key.decode()):
        assert forbidden not in (captured.out + captured.err + caplog.text)


def test_load_camara_identity_populates_preserves_and_rotates_cpf_mask_hash(v2_engine):
    from pipelines.camara_identity_loader import load_camara_identity
    from pipelines.cpf_mask import cpf_mask_hash_from_cpf

    key_v1 = b"synthetic-camara-rotation-key-v1"
    key_v2 = b"synthetic-camara-rotation-key-v2"

    # 1. Load with key_v1 -> populates person.cpf_mask_hash
    first = load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57),
                                 partition_key="TEST-camara-mask", hmac_key=key_v1)
    assert first.ok, first.error
    assert first.stats["cpf_mask_hashes"] == 3
    with v2_engine.connect() as conn:
        mask_v1 = conn.execute(text(
            "SELECT p.cpf_mask_hash FROM person p "
            "JOIN person_identity i ON i.person_id = p.id AND i.source = 'camara' AND i.source_id = '9990001'"
        )).scalar_one()
    assert mask_v1 == cpf_mask_hash_from_cpf("99900000011", "Zztest Alfa Ávila da Silva", key_v1)

    # 2. Reload without key -> preserves existing cpf_mask_hash (never wipes it to NULL)
    no_key = load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57),
                                  partition_key="TEST-camara-mask", hmac_key=None)
    assert no_key.ok and no_key.stats["cpf_mask_hashes"] == 0
    with v2_engine.connect() as conn:
        after_no_key = conn.execute(text(
            "SELECT p.cpf_mask_hash FROM person p "
            "JOIN person_identity i ON i.person_id = p.id AND i.source = 'camara' AND i.source_id = '9990001'"
        )).scalar_one()
    assert after_no_key == mask_v1

    # 3. Rotate to key_v2 -> overwrites cpf_mask_hash cleanly while keeping existing person_identity
    rotated = load_camara_identity(v2_engine, FixtureHttp(CAMARA_ROUTES), (56, 57),
                                   partition_key="TEST-camara-mask", hmac_key=key_v2, refresh_cpf_mask=True)
    assert rotated.ok and rotated.stats["existing"] == 3 and rotated.stats["cpf_mask_hashes"] == 3
    with v2_engine.connect() as conn:
        mask_v2 = conn.execute(text(
            "SELECT p.cpf_mask_hash FROM person p "
            "JOIN person_identity i ON i.person_id = p.id AND i.source = 'camara' AND i.source_id = '9990001'"
        )).scalar_one()
    assert mask_v2 == cpf_mask_hash_from_cpf("99900000011", "Zztest Alfa Ávila da Silva", key_v2)
    assert mask_v2 != mask_v1


def test_load_camara_identity_counts_pre_adr032_cache_missing_mask_hash_and_refreshes(v2_engine, tmp_path):
    from pipelines.camara_identity_loader import load_camara_identity
    from pipelines.cpf_mask import cpf_mask_hash_from_cpf

    raw = json.loads((FIXTURES / "camara" / "deputies.json").read_text(encoding="utf-8"))
    key = b"synthetic-camara-cache-key-00001"
    fetches: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        fetches.append(str(request.url))
        if request.url.path.endswith("/deputados"):
            return httpx.Response(200, json=raw["lists"]["56"])
        dep_id = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=raw["details"][dep_id])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    http = CachedHttp(client, cache_dir=tmp_path, sleep=lambda _: None, clock=lambda: 0.0)

    # First run without key populates legacy-shaped cache (has cpf_hash, no cpf, no cpf_mask_hash)
    legacy = load_camara_identity(v2_engine, http, (56,), partition_key="TEST-camara-cache", hmac_key=None)
    assert legacy.ok
    calls_after_legacy = len(fetches)

    # Re-run with key using cache: detects missing cpf_mask_hash in cache without unexpected refetch
    cached_run = load_camara_identity(v2_engine, http, (56,), partition_key="TEST-camara-cache", hmac_key=key)
    assert cached_run.ok
    assert cached_run.stats["cpf_mask_hash_missing_in_cache"] == 1
    assert len(fetches) == calls_after_legacy

    # Re-run with refresh_cpf_mask=True: bypasses stale detail cache and backfills person.cpf_mask_hash
    refreshed = load_camara_identity(
        v2_engine, http, (56,), partition_key="TEST-camara-cache", hmac_key=key, refresh_cpf_mask=True,
    )
    assert refreshed.ok
    assert refreshed.stats["cpf_mask_hashes"] == 1
    assert refreshed.stats["cpf_mask_hash_missing_in_cache"] == 0
    assert len(fetches) == calls_after_legacy + 1
    with v2_engine.connect() as conn:
        stored = conn.execute(text(
            "SELECT p.cpf_mask_hash FROM person p "
            "JOIN person_identity i ON i.person_id = p.id AND i.source = 'camara' AND i.source_id = '9990001'"
        )).scalar_one()
    assert stored == cpf_mask_hash_from_cpf("99900000011", "Zztest Alfa Ávila da Silva", key)

    calls_after_refresh = len(fetches)
    subsequent = load_camara_identity(v2_engine, http, (56,), partition_key="TEST-camara-cache", hmac_key=key)
    assert subsequent.ok
    assert subsequent.stats["cpf_mask_hashes"] == 1
    assert subsequent.stats["cpf_mask_hash_missing_in_cache"] == 0
    assert len(fetches) == calls_after_refresh

    raw_cpf = "99900000011"
    middle = "000000"
    cache_files = list(tmp_path.glob("**/*.json"))
    assert cache_files
    for cache_file in cache_files:
        text_content = cache_file.read_text(encoding="utf-8")
        assert raw_cpf not in text_content
        assert middle not in text_content
    detail_cache = [f for f in cache_files if "ultimoStatus" in f.read_text(encoding="utf-8")][0]
    assert stored in detail_cache.read_text(encoding="utf-8")
