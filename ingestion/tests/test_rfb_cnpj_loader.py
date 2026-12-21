"""rfb_cnpj_loader on real PostgreSQL with sentinel suppliers (CNPJ root 999xxxxx) and fixture release ZIPs."""
import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text

from pipelines import rfb_cnpj_loader as loader
from pipelines.profiles import DataProfile, GraphRule
from pipelines.rfb_cnpj_reader import RfbFormatError
from tests import rfb_fixtures as fx

SNAP = fx.SNAPSHOT
SUPPLIERS = {
    fx.SUPPLIER_CONSTRUTORA: "ZZTEST CONSTRUTORA",
    fx.SUPPLIER_MEI: "ZZTEST MEI JOSE",
    fx.SUPPLIER_BRANCH: "ZZTEST COMERCIO FILIAL",
}


def _profile(partners: bool = True) -> DataProfile:
    return DataProfile("full", "", frozenset(), GraphRule(True, None, frozenset(), None), partners)


@pytest.fixture
def suppliers(v2_engine):
    ids = {}
    with v2_engine.begin() as conn:
        for cnpj, name in SUPPLIERS.items():
            ids[cnpj] = conn.execute(text(
                "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
                "VALUES (:k, :c, 'company', :n) RETURNING id"), {"k": f"cnpj:{cnpj}", "c": cnpj, "n": name}).scalar_one()
    return ids


@pytest.fixture
def release(tmp_path):
    return fx.make_release_dir(tmp_path / "release")


def _run(engine, release, *, snapshot=SNAP, profile=None, folder_last_modified="Tue, 13 Oct 2026 22:09:31 GMT"):
    return loader.load_rfb(engine, loader.LocalRelease(release), snapshot=snapshot, profile=profile or _profile(),
                           folder_last_modified=folder_last_modified, cnpj_prefix="999")


def _rows(engine, sql, **params):
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def _registry(engine, supplier_id):
    return _rows(engine, "SELECT * FROM supplier_registry WHERE supplier_id = :s", s=supplier_id)[0]


def test_registry_card_of_a_headquarters_supplier(v2_engine, suppliers, release):
    result = _run(v2_engine, release)
    assert result.ok, result.error
    row = _registry(v2_engine, suppliers[fx.SUPPLIER_CONSTRUTORA])
    assert row["cnpj_basico"] == "99900001" and row["legal_name"] == "ZZTEST CONSTRUTORA LTDA"
    assert (row["legal_nature_code"], row["legal_nature"]) == ("2062", "Sociedade Empresária Limitada")
    assert row["share_capital_brl"] == Decimal("150000.50")
    assert (row["company_size_code"], row["company_size"]) == ("05", "Demais")
    assert row["is_headquarters"] is True
    assert (row["registration_status_code"], row["registration_status"]) == ("02", "Ativa")
    assert row["registration_status_date"] == date(2022, 3, 15) and row["opening_date"] == date(2022, 3, 15)
    assert (row["cnae_main_code"], row["cnae_main"]) == ("4120400", "Construção de edifícios")
    assert row["cnae_secondary_codes"] == ["4399103", "4211101"]
    assert (row["uf"], row["municipality_code"], row["municipality"]) == ("PI", "1219", "TERESINA")
    assert row["snapshot"] == SNAP and len(row["source_row_hash"]) == 64


def test_the_headquarters_speaks_for_a_supplier_whose_cnpj_is_a_branch(v2_engine, suppliers, release):
    assert _run(v2_engine, release).ok
    row = _registry(v2_engine, suppliers[fx.SUPPLIER_BRANCH])
    assert row["is_headquarters"] is False                         # identificador_matriz_filial == "2"
    assert row["opening_date"] == date(2010, 1, 1)                 # the headquarters' date, not the branch's 2024
    assert (row["uf"], row["municipality_code"], row["municipality"]) == ("RJ", "6001", "RIO DE JANEIRO")
    assert row["cnae_main_code"] == "4711301"
    assert (row["registration_status_code"], row["registration_status"], row["registration_status_date"]) == (
        "03", "Suspensa", None)
    assert row["legal_name"] == "ZZTEST COMERCIO SA"


def test_active_branch_keeps_own_status_when_0001_is_closed(v2_engine, tmp_path):
    with v2_engine.begin() as conn:
        sid = conn.execute(text(
            "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
            "VALUES ('cnpj:99900040000210', '99900040000210', 'company', 'ZZTEST FILIAL ATIVA') RETURNING id"
        )).scalar_one()
    empresas = [fx.empresa("99900040", "ZZTEST EMPRESA FILIAL ATIVA LTDA", "2062", "10000,00", "03")]
    estabelecimentos = [
        fx.estabelecimento("99900040", "0001", "29", "1", "08", "20200101", "20100101", "4711301", uf="SP", municipio="7107"),
        fx.estabelecimento("99900040", "0002", "10", "2", "02", "20230501", "20230501", "4711302", uf="RJ", municipio="6001"),
    ]
    release = fx.make_release_dir(tmp_path / "rel_active_branch", empresas=empresas, estabelecimentos=estabelecimentos, socios=[])
    result = _run(v2_engine, release)
    assert result.ok, result.error
    row = _registry(v2_engine, sid)
    assert row["is_headquarters"] is False
    assert (row["registration_status_code"], row["registration_status"], row["registration_status_date"]) == (
        "02", "Ativa", date(2023, 5, 1))
    assert (row["uf"], row["municipality_code"], row["municipality"]) == ("RJ", "6001", "RIO DE JANEIRO")
    assert row["cnae_main_code"] == "4711302"
    assert row["opening_date"] == date(2010, 1, 1)


def test_head_office_not_0001_is_identified_by_matriz_flag(v2_engine, tmp_path):
    with v2_engine.begin() as conn:
        sid_hq = conn.execute(text(
            "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
            "VALUES ('cnpj:99900041000201', '99900041000201', 'company', 'ZZTEST MATRIZ 0002') RETURNING id"
        )).scalar_one()
        sid_branch = conn.execute(text(
            "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
            "VALUES ('cnpj:99900042000281', '99900042000281', 'company', 'ZZTEST FILIAL MATRIZ 0003') RETURNING id"
        )).scalar_one()
    empresas = [
        fx.empresa("99900041", "ZZTEST MATRIZ NAO 0001 LTDA", "2062", "5000,00", "03"),
        fx.empresa("99900042", "ZZTEST MATRIZ 0003 LTDA", "2062", "8000,00", "03"),
    ]
    estabelecimentos = [
        # 99900041: 0001 is a closed branch, 0002 is the active head office
        fx.estabelecimento("99900041", "0001", "20", "2", "08", "20200101", "20180101", "4711301", uf="SP", municipio="7107"),
        fx.estabelecimento("99900041", "0002", "01", "1", "02", "20150601", "20150601", "4711302", uf="MG", municipio="4123"),
        # 99900042: 0001 is a closed branch, 0002 is an active branch, 0003 is the true head office
        fx.estabelecimento("99900042", "0001", "00", "2", "08", "20200101", "20150101", "4711301", uf="SP", municipio="7107"),
        fx.estabelecimento("99900042", "0002", "81", "2", "02", "20240101", "20240101", "4711302", uf="RJ", municipio="6001"),
        fx.estabelecimento("99900042", "0003", "62", "1", "02", "20120304", "20120304", "4711301", uf="PI", municipio="1219"),
    ]
    release = fx.make_release_dir(tmp_path / "rel_hq_not_0001", empresas=empresas, estabelecimentos=estabelecimentos, socios=[])
    result = _run(v2_engine, release)
    assert result.ok, result.error

    row_hq = _registry(v2_engine, sid_hq)
    assert row_hq["is_headquarters"] is True
    assert row_hq["registration_status"] == "Ativa"
    assert (row_hq["uf"], row_hq["municipality"], row_hq["cnae_main_code"]) == ("MG", "BELO HORIZONTE", "4711302")
    assert row_hq["opening_date"] == date(2015, 6, 1)

    row_branch = _registry(v2_engine, sid_branch)
    assert row_branch["is_headquarters"] is False
    assert row_branch["registration_status"] == "Ativa"
    assert (row_branch["uf"], row_branch["municipality"], row_branch["cnae_main_code"]) == ("RJ", "RIO DE JANEIRO", "4711302")
    assert row_branch["opening_date"] == date(2012, 3, 4)


def test_a_cpf_embedded_in_a_mei_name_is_masked_before_it_is_stored(v2_engine, suppliers, release):
    result = _run(v2_engine, release)
    assert _registry(v2_engine, suppliers[fx.SUPPLIER_MEI])["legal_name"] == "ZZTEST JOSE DA SILVA"
    assert result.stats["names_cpf_masked"] == 1
    assert _registry(v2_engine, suppliers[fx.SUPPLIER_MEI])["registration_status"] == "Baixada"


def test_partners_are_stored_as_the_registry_publishes_them(v2_engine, suppliers, release):
    result = _run(v2_engine, release)
    construtora = _rows(v2_engine, "SELECT * FROM supplier_partner WHERE supplier_id = :s ORDER BY partner_name",
                        s=suppliers[fx.SUPPLIER_CONSTRUTORA])
    assert [(p["partner_kind"], p["partner_name"], p["partner_name_norm"], p["partner_document"],
             p["qualification_code"], p["qualification"], p["entry_date"]) for p in construtora] == [
        ("legal_entity", "ZZTEST HOLDING SA", "ZZTEST HOLDING SA", "99900099", "22", "Sócio", date(2023, 1, 1)),
        ("natural_person", "ZZTEST SOCIO UM", "ZZTEST SOCIO UM", "***111222**", "49", "Sócio-Administrador", date(2022, 3, 15)),
    ]
    branch = _rows(v2_engine, "SELECT partner_kind, partner_document, entry_date FROM supplier_partner "
                              "WHERE supplier_id = :s ORDER BY partner_kind", s=suppliers[fx.SUPPLIER_BRANCH])
    assert branch == [{"partner_kind": "foreign", "partner_document": "***000000**", "entry_date": date(2021, 12, 1)},
                      {"partner_kind": "natural_person", "partner_document": "***333444**", "entry_date": None}]
    assert not _rows(v2_engine, "SELECT 1 FROM supplier_partner WHERE supplier_id = :s", s=suppliers[fx.SUPPLIER_MEI])
    assert (result.stats["partners_natural"], result.stats["partners_legal"], result.stats["partners_foreign"]) == (2, 1, 1)


def test_nothing_beyond_the_minimum_is_stored(v2_engine, suppliers, release):
    assert _run(v2_engine, release).ok
    stored = json.dumps(_rows(v2_engine, "SELECT * FROM supplier_partner"), default=str) + json.dumps(
        _rows(v2_engine, "SELECT * FROM supplier_registry"), default=str)
    for leaked in ("REPRESENTANTE", "***999888**", "contato@example.invalid", "DAS FLORES", "64000000", "99999999"):
        assert leaked not in stored


def test_only_the_supplier_universe_is_kept(v2_engine, suppliers, release):
    result = _run(v2_engine, release)
    assert {r["cnpj_basico"] for r in _rows(v2_engine, "SELECT cnpj_basico FROM supplier_registry")} == {
        "99900001", "99900002", "99900003"}
    assert result.source_rows == 3 and result.persisted_rows == 3
    assert not _rows(v2_engine, "SELECT 1 FROM supplier_partner WHERE partner_name LIKE '%OUTRO%'")


def test_lookups_are_stored_per_snapshot(v2_engine, suppliers, release):
    assert _run(v2_engine, release).ok
    kinds = {r["kind"]: r["n"] for r in _rows(
        v2_engine, "SELECT kind, count(*) AS n FROM registry_lookup WHERE snapshot = :s GROUP BY kind", s=SNAP)}
    assert kinds == {"cnae": 5, "natureza": 3, "qualificacao": 3, "motivo": 2, "municipio": 4}


def test_the_load_is_logged_reconciled_and_carries_its_stats(v2_engine, suppliers, release):
    result = _run(v2_engine, release)
    assert result.status == "ok" and result.source_sum == Decimal("155000.50") == result.persisted_sum
    log = _rows(v2_engine, "SELECT * FROM dataset_partition WHERE source = 'rfb_cnpj' AND partition_key = :k", k=SNAP)
    assert len(log) == 1 and log[0]["status"] == "ok" and log[0]["profile"] == "full"
    assert (log[0]["source_rows"], log[0]["persisted_rows"]) == (3, 3)
    stats = log[0]["stats"]
    assert stats["empresas_rows"] == 4 and stats["estabelecimentos_rows"] == 6 and stats["socios_rows"] == 5
    assert stats["suppliers_total"] == 3 and stats["suppliers_without_registry"] == 0 and stats["branch_suppliers"] == 1
    assert stats["folder_last_modified"] == "Tue, 13 Oct 2026 22:09:31 GMT"
    assert stats["lookup_rows"] == 17 and stats["unknown_lookup_codes"] == 0 and stats["partner_documents_rejected"] == 0


def test_a_supplier_missing_from_the_release_is_counted_not_invented(v2_engine, suppliers, release):
    with v2_engine.begin() as conn:
        conn.execute(text("INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) VALUES "
                          "('cnpj:99900077000100', '99900077000100', 'company', 'ZZTEST AUSENTE')"))
    result = _run(v2_engine, release)
    assert result.ok and result.stats["suppliers_total"] == 4 and result.stats["suppliers_without_registry"] == 1


def test_reload_is_idempotent_and_a_new_snapshot_replaces_the_old_one(v2_engine, suppliers, release):
    assert _run(v2_engine, release).ok
    second = _run(v2_engine, release)
    assert second.ok and second.stats["deleted_rows"] == 3
    third = _run(v2_engine, release, snapshot="TEST-2099-02")
    assert third.ok
    assert {r["snapshot"] for r in _rows(v2_engine, "SELECT snapshot FROM supplier_registry")} == {"TEST-2099-02"}
    assert {r["snapshot"] for r in _rows(v2_engine, "SELECT snapshot FROM supplier_partner")} == {"TEST-2099-02"}
    assert {r["snapshot"] for r in _rows(v2_engine, "SELECT DISTINCT snapshot FROM registry_lookup WHERE snapshot LIKE 'TEST-%'")} == {"TEST-2099-02"}
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_partner")[0]["n"] == 4


def test_a_sentinel_load_never_touches_rows_of_a_real_snapshot(v2_engine, suppliers, release):
    with v2_engine.begin() as conn:
        conn.execute(text("INSERT INTO registry_lookup (snapshot, kind, code, label) VALUES ('2000-01', 'cnae', '0000000', 'ZZTEST')"))
    try:
        assert _run(v2_engine, release).ok
        assert _rows(v2_engine, "SELECT label FROM registry_lookup WHERE snapshot = '2000-01'") == [{"label": "ZZTEST"}]
    finally:
        with v2_engine.begin() as conn:
            conn.execute(text("DELETE FROM registry_lookup WHERE snapshot = '2000-01'"))


def test_the_profile_can_leave_the_partners_out(v2_engine, suppliers, release):
    result = _run(v2_engine, release, profile=_profile(partners=False))
    assert result.ok and result.stats["partners_skipped"] == 1 and "socios_rows" not in result.stats
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_partner")[0]["n"] == 0
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 3


def test_the_privacy_gate_rolls_the_load_back_and_keeps_the_previous_rows(v2_engine, suppliers, release, monkeypatch):
    assert _run(v2_engine, release).ok
    before = _rows(v2_engine, "SELECT supplier_id, legal_name, source_row_hash FROM supplier_registry ORDER BY supplier_id")
    monkeypatch.setattr(loader, "mask_cpf_runs", lambda raw: raw)     # a regression that stops masking names
    failed = _run(v2_engine, release, snapshot="TEST-2099-02")
    assert failed.status == "error" and "PrivacyGateError" in failed.error
    assert _rows(v2_engine, "SELECT supplier_id, legal_name, source_row_hash FROM supplier_registry ORDER BY supplier_id") == before
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_partner")[0]["n"] == 4
    log = _rows(v2_engine, "SELECT status FROM dataset_partition WHERE source = 'rfb_cnpj' AND partition_key = 'TEST-2099-02'")
    assert log == [{"status": "error"}]


def test_gate_function_flags_an_unmasked_cpf_anywhere_in_scope(v2_engine, suppliers):
    sid = suppliers[fx.SUPPLIER_MEI]
    with v2_engine.begin() as conn:
        conn.execute(text("INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, snapshot, "
                          "source_row_hash) VALUES (:s, 'natural_person', 'ZZTEST FULANO 123.456.789-01', 'ZZTEST FULANO', "
                          ":snap, repeat('a', 64))"), {"s": sid, "snap": SNAP})
    with v2_engine.connect() as conn:
        with pytest.raises(loader.PrivacyGateError):
            loader.assert_no_cpf_runs(conn, SNAP)


def test_the_database_refuses_a_full_cpf_as_a_partner_document(v2_engine, suppliers):
    from sqlalchemy.exc import IntegrityError
    for kind, document in (("natural_person", "12345678901"), ("foreign", "123.456.789-01"), ("legal_entity", "***123456**")):
        with pytest.raises(IntegrityError):
            with v2_engine.begin() as conn:
                conn.execute(text("INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, "
                                  "partner_document, snapshot, source_row_hash) VALUES (:s, :k, 'ZZTEST', 'ZZTEST', :d, :snap, "
                                  "repeat('b', 64))"), {"s": suppliers[fx.SUPPLIER_MEI], "k": kind, "d": document, "snap": SNAP})


def test_a_published_full_cpf_is_dropped_and_counted_never_stored(v2_engine, suppliers, tmp_path):
    bad = fx.SOCIOS + [fx.socio("99900002", "2", "ZZTEST SOCIO MEI", "12345678901")]
    release = fx.make_release_dir(tmp_path / "bad", socios=bad)
    result = _run(v2_engine, release)
    assert result.ok and result.stats["partner_documents_rejected"] == 1
    assert _rows(v2_engine, "SELECT partner_document FROM supplier_partner WHERE partner_name = 'ZZTEST SOCIO MEI'") == [
        {"partner_document": None}]


def test_a_release_with_no_supplier_of_ours_is_an_error_not_an_empty_success(v2_engine, suppliers, tmp_path):
    other = fx.make_release_dir(tmp_path / "other", empresas=[fx.empresa("99900009", "ZZTEST X", "2062", "1,00", "05")],
                                estabelecimentos=[fx.estabelecimento("99900009", "0001", "00", "1", "02", "20200101", "20200101", "4711301")],
                                socios=[fx.socio("99900009", "2", "ZZTEST Y", "***555666**")])
    assert _run(v2_engine, other).status == "error"
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 0


def test_a_layout_change_fails_the_run_before_any_write(v2_engine, suppliers, tmp_path):
    broken = fx.make_release_dir(tmp_path / "broken", empresas=['"99900001";"ZZTEST";"2062"'])
    with pytest.raises(RfbFormatError):
        _run(v2_engine, broken)
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 0
    assert not _rows(v2_engine, "SELECT 1 FROM dataset_partition WHERE source = 'rfb_cnpj' AND partition_key = :k", k=SNAP)


def test_missing_release_files_are_reported(v2_engine, suppliers, tmp_path):
    release = fx.make_release_dir(tmp_path / "partial")
    (release / "Socios1.zip").unlink()
    (release / "Cnaes.zip").unlink()
    names = loader.LocalRelease(release).names()
    assert "Socios1.zip" not in names
    with pytest.raises(loader.ReleaseError, match="Cnaes"):
        _run(v2_engine, release)


# --- WebDAV share (HTTP boundary fake: httpx.MockTransport; no network) -----------------------------------------

MULTISTATUS = """<?xml version="1.0"?>
<d:multistatus xmlns:d="DAV:">
<d:response><d:href>/public.php/webdav/Dados/Cadastros/CNPJ/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
<d:response><d:href>/public.php/webdav/Dados/Cadastros/CNPJ/2026-09/</d:href><d:propstat><d:prop><d:getlastmodified>Mon, 14 Sep 2026 22:00:00 GMT</d:getlastmodified><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
<d:response><d:href>/public.php/webdav/Dados/Cadastros/CNPJ/2026-10/</d:href><d:propstat><d:prop><d:getlastmodified>Tue, 13 Oct 2026 22:09:31 GMT</d:getlastmodified><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
<d:response><d:href>/public.php/webdav/Dados/Cadastros/CNPJ/cnpj.tar.gz</d:href><d:propstat><d:prop><d:getlastmodified>Tue, 13 Oct 2026 22:09:31 GMT</d:getlastmodified><d:getcontentlength>63954782749</d:getcontentlength><d:resourcetype/></d:prop></d:propstat></d:response>
<d:response><d:href>/public.php/webdav/Dados/Cadastros/CNPJ/Documentos/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
</d:multistatus>"""


def _share(tmp_path, release, handler_log=None, truncate=None):
    """A fake WebDAV share serving the fixture release under /2026-10/."""
    base = "/public.php/webdav/Dados/Cadastros/CNPJ"
    files = {p.name: p.read_bytes() for p in release.glob("*.zip")}

    def handler(request: httpx.Request) -> httpx.Response:
        if handler_log is not None:
            handler_log.append((request.method, request.url.path, request.headers.get("authorization")))
        if request.method == "PROPFIND" and request.url.path.rstrip("/") == base:
            return httpx.Response(207, text=MULTISTATUS)
        if request.method == "PROPFIND" and request.url.path.rstrip("/") == f"{base}/2026-10":
            body = "".join(
                f"<d:response><d:href>{base}/2026-10/{n}</d:href><d:propstat><d:prop><d:getlastmodified>Tue, 13 Oct 2026 22:00:00 GMT</d:getlastmodified>"
                f"<d:getcontentlength>{len(b)}</d:getcontentlength><d:resourcetype/></d:prop></d:propstat></d:response>" for n, b in files.items())
            folder = (f"<d:response><d:href>{base}/2026-10/</d:href><d:propstat><d:prop><d:getlastmodified>Tue, 13 Oct 2026 22:09:31 GMT"
                      "</d:getlastmodified><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>")
            return httpx.Response(207, text=f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">{folder}{body}</d:multistatus>')
        if request.method == "GET" and request.url.path.startswith(f"{base}/2026-10/"):
            data = files[request.url.path.rsplit("/", 1)[1]]
            return httpx.Response(200, content=data[:truncate] if truncate else data)
        return httpx.Response(404)

    share = loader.RfbShare(base_url="https://rfb.test/public.php/webdav", token="TESTTOKEN", path="Dados/Cadastros/CNPJ")
    return share, httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_list_snapshots_picks_the_month_folders_in_order(tmp_path, release):
    share, client = _share(tmp_path, release)
    assert loader.list_snapshots(client, share) == [("2026-09", "Mon, 14 Sep 2026 22:00:00 GMT"),
                                                    ("2026-10", "Tue, 13 Oct 2026 22:09:31 GMT")]


def test_the_share_is_read_with_the_token_as_basic_auth_user(tmp_path, release):
    log = []
    share, client = _share(tmp_path, release, log)
    loader.list_snapshots(client, share)
    assert log[0][0] == "PROPFIND" and log[0][2].startswith("Basic ")
    import base64
    assert base64.b64decode(log[0][2][6:]) == b"TESTTOKEN:"


def test_load_from_the_share_downloads_one_zip_at_a_time_and_leaves_no_cache(v2_engine, suppliers, tmp_path, release):
    share, client = _share(tmp_path, release)
    cache = tmp_path / "cache"
    result = loader.load_from_share(v2_engine, share, client, snapshot="2026-10", profile=_profile(), cache_dir=cache,
                                    cnpj_prefix="999", snapshot_prefix="TEST-")
    assert result.ok, result.error
    assert result.stats["folder_last_modified"] == "Tue, 13 Oct 2026 22:09:31 GMT"
    assert not any(cache.rglob("*.zip")) and not any(cache.rglob("*.part"))
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 3


def _gets(log):
    return [path.rsplit("/", 1)[1] for method, path, _ in log if method == "GET"]


def test_a_failed_run_keeps_the_zips_and_the_retry_downloads_nothing_again(v2_engine, suppliers, tmp_path, release):
    """A layout error halfway through (here: a damaged Socios part) leaves the ZIPs already downloaded in the cache; the
    retry on the repaired share reuses every complete ZIP and downloads only what was missing or damaged; only the
    successful load deletes them."""
    damaged = fx.make_release_dir(tmp_path / "damaged", socios=['"99900001";"2"'])      # Socios with a short record
    log = []
    share, client = _share(tmp_path, damaged, log)
    cache = tmp_path / "cache"
    with pytest.raises(RfbFormatError):
        loader.load_from_share(v2_engine, share, client, snapshot="2026-10", profile=_profile(), cache_dir=cache,
                               cnpj_prefix="999", snapshot_prefix="TEST-")
    cached = sorted(p.name for p in (cache / "rfb" / "2026-10").glob("*.zip"))
    assert {"Empresas0.zip", "Empresas1.zip", "Estabelecimentos0.zip", "Estabelecimentos1.zip", "Cnaes.zip"} <= set(cached)
    assert not any(cache.rglob("*.part"))
    first_gets = _gets(log)
    assert len(first_gets) == len(set(first_gets))                                       # nothing twice within a run

    repaired_log = []
    share, client = _share(tmp_path, release, repaired_log)
    result = loader.load_from_share(v2_engine, share, client, snapshot="2026-10", profile=_profile(), cache_dir=cache,
                                    cnpj_prefix="999", snapshot_prefix="TEST-")
    assert result.ok, result.error
    downloaded = set(_gets(repaired_log))
    assert downloaded.isdisjoint({"Empresas0.zip", "Empresas1.zip", "Estabelecimentos0.zip", "Estabelecimentos1.zip", "Cnaes.zip"})
    assert any(n.startswith("Socios") for n in downloaded)                               # the damaged part (size differs) is fetched again
    assert not any(cache.rglob("*.zip")) and not any(cache.rglob("*.part"))               # success deletes everything


def test_a_cached_zip_of_the_wrong_size_is_downloaded_again(tmp_path, release):
    log = []
    share, client = _share(tmp_path, release, log)
    cache = tmp_path / "cache"
    stale = cache / "rfb" / "2026-10" / "Cnaes.zip"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"truncated")
    with loader.WebDavRelease(client, share, "2026-10", cache).open("Cnaes.zip") as path:
        assert path.read_bytes() == (release / "Cnaes.zip").read_bytes()
    assert _gets(log) == ["Cnaes.zip"]


def test_a_complete_cached_zip_is_reused_without_a_request(tmp_path, release):
    log = []
    share, client = _share(tmp_path, release, log)
    cache = tmp_path / "cache"
    cached = cache / "rfb" / "2026-10" / "Cnaes.zip"
    cached.parent.mkdir(parents=True)
    cached.write_bytes((release / "Cnaes.zip").read_bytes())
    with loader.WebDavRelease(client, share, "2026-10", cache).open("Cnaes.zip") as path:
        assert path == cached
    assert _gets(log) == []


def test_a_truncated_download_is_refused(v2_engine, suppliers, tmp_path, release):
    share, client = _share(tmp_path, release, truncate=50)
    with pytest.raises(loader.ReleaseError, match="size"):
        loader.load_from_share(v2_engine, share, client, snapshot="2026-10", profile=_profile(), cache_dir=tmp_path / "cache",
                               cnpj_prefix="999", snapshot_prefix="TEST-")
    assert not any((tmp_path / "cache").rglob("*.zip"))


def test_newest_snapshot_is_the_default(tmp_path, release):
    share, client = _share(tmp_path, release)
    assert loader.newest_snapshot(client, share) == "2026-10"


def test_the_share_comes_from_settings(monkeypatch):
    monkeypatch.setenv("RFB_WEBDAV_URL", "https://example.test/dav")
    monkeypatch.setenv("RFB_SHARE_TOKEN", "abc")
    monkeypatch.setenv("RFB_CNPJ_PATH", "x/y")
    share = loader.RfbShare.from_env()
    assert (share.base_url, share.token, share.path) == ("https://example.test/dav", "abc", "x/y")
    assert loader.RfbShare.from_env().folder_url("2026-10").endswith("/x/y/2026-10")


@pytest.mark.parametrize("argv", [["--dir", "/nonexistent"], ["--snapshot", "2026-1"], ["--snapshot", "latest"]])
def test_the_cli_rejects_bad_arguments_before_touching_the_database(argv):
    with pytest.raises(SystemExit) as exit_info:
        loader.main(argv)
    assert exit_info.value.code == 2


def test_a_server_error_is_retried_then_the_file_arrives(tmp_path, release):
    """The HTTP boundary answers 503 twice and then serves the file: the third attempt succeeds."""
    calls = {"n": 0}
    data = (release / "Cnaes.zip").read_bytes()
    base = "/public.php/webdav/Dados/Cadastros/CNPJ/2026-10"

    def handler(request):
        if request.method == "PROPFIND":
            return httpx.Response(207, text=(
                f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:"><d:response><d:href>{base}/Cnaes.zip</d:href><d:propstat><d:prop>'
                f"<d:getcontentlength>{len(data)}</d:getcontentlength><d:resourcetype/></d:prop></d:propstat></d:response></d:multistatus>"))
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, content=data)

    share = loader.RfbShare(base_url="https://rfb.test/public.php/webdav")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    cache = tmp_path / "cache"
    with loader.WebDavRelease(client, share, "2026-10", cache).open("Cnaes.zip") as path:
        assert path.read_bytes() == data
    assert calls["n"] == 3
    assert [p.name for p in cache.rglob("*.zip")] == ["Cnaes.zip"]      # kept for a retry until cleanup()


# --- optional extra CNPJs (private 0600 local output, zero DB writes) ------------------------------------------

def test_extra_cnpjs_writes_private_0600_file_without_changing_database(v2_engine, suppliers, release, tmp_path):
    import stat
    baseline = _run(v2_engine, release)
    assert baseline.ok, baseline.error
    before_suppliers = _rows(v2_engine, "SELECT id, cnpj, kind, canonical_name FROM supplier ORDER BY id")
    before_registry = _rows(v2_engine, "SELECT supplier_id, cnpj_basico, legal_name, source_row_hash FROM supplier_registry ORDER BY supplier_id")
    before_partners = _rows(v2_engine, "SELECT supplier_id, partner_kind, partner_name, partner_document, source_row_hash FROM supplier_partner ORDER BY source_row_hash")

    out_path = tmp_path / "private" / "extra.json"
    result = loader.load_rfb(
        v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(),
        folder_last_modified="Tue, 13 Oct 2026 22:09:31 GMT", cnpj_prefix="999",
        extra_cnpjs=["99.900.009/0001-00", fx.NOT_A_SUPPLIER], extra_out=out_path,
    )
    assert result.ok, result.error
    assert _rows(v2_engine, "SELECT id, cnpj, kind, canonical_name FROM supplier ORDER BY id") == before_suppliers
    assert _rows(v2_engine, "SELECT supplier_id, cnpj_basico, legal_name, source_row_hash FROM supplier_registry ORDER BY supplier_id") == before_registry
    assert _rows(v2_engine, "SELECT supplier_id, partner_kind, partner_name, partner_document, source_row_hash FROM supplier_partner ORDER BY source_row_hash") == before_partners
    assert result.source_rows == baseline.source_rows and result.source_sum == baseline.source_sum

    assert out_path.is_file()
    assert stat.S_IMODE(out_path.stat().st_mode) == 0o600
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["snapshot"] == SNAP and payload["partners_included"] is True and payload["not_found"] == []
    assert len(payload["companies"]) == 1
    company = payload["companies"][0]
    assert company["cnpj"] == fx.NOT_A_SUPPLIER and company["cnpj_basico"] == "99900009"
    assert company["legal_name"] == 'ZZTEST OUTRA "EMPRESA"\nLTDA'
    assert company["legal_nature_code"] == "2062" and company["legal_nature"] == "Sociedade Empresária Limitada"
    assert company["share_capital_brl"] == "10.00" and company["company_size"] == "Demais"
    assert company["is_headquarters"] is True and company["registration_status"] == "Ativa"
    assert company["opening_date"] == "2020-01-01" and company["cnae_main_code"] == "4711301"
    assert (company["uf"], company["municipality_code"], company["municipality"]) == ("PI", "1219", "TERESINA")
    assert company["partners"] == [{
        "partner_kind": "natural_person",
        "partner_name": 'ZZTEST SOCIO "OUTRO"\nDOIS',
        "partner_name_norm": "ZZTEST SOCIO OUTRO DOIS",
        "partner_document": "***555666**",
        "qualification_code": "49",
        "qualification": "Sócio-Administrador",
        "entry_date": "2022-03-15",
    }]
    raw_text = out_path.read_text(encoding="utf-8")
    for leaked in ("contato@example.invalid", "DAS FLORES", "64000000", "99999999"):
        assert leaked not in raw_text


def test_extra_cnpjs_branch_uses_headquarters_and_missing_is_reported_not_invented(v2_engine, suppliers, tmp_path):
    empresas = fx.EMPRESAS + [fx.empresa("99900020", "ZZTEST EXTRA FILIAL SA", "2046", "10000000000,00", "05")]
    estabelecimentos = fx.ESTABELECIMENTOS + [
        fx.estabelecimento("99900020", "0001", "11", "1", "02", "20110501", "20110501", "4711301", uf="SP", municipio="7107"),
        fx.estabelecimento("99900020", "0002", "92", "2", "03", "20240101", "20240101", "4711302", uf="RJ", municipio="6001"),
    ]
    socios = fx.SOCIOS + [fx.socio("99900020", "2", "ZZTEST SOCIO EXTRA", "***777888**", "49", "20110501")]
    release = fx.make_release_dir(tmp_path / "rel", empresas=empresas, estabelecimentos=estabelecimentos, socios=socios)
    out_path = tmp_path / "extra.json"

    result = loader.load_rfb(
        v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(), cnpj_prefix="999",
        extra_cnpjs=["99900020000292", "99900088000100"], extra_out=out_path,
    )
    assert result.ok, result.error
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["not_found"] == ["99900088000100"]
    assert len(payload["companies"]) == 1
    company = payload["companies"][0]
    assert company["cnpj"] == "99900020000292" and company["is_headquarters"] is False
    assert company["opening_date"] == "2011-05-01"
    assert company["uf"] == "RJ" and company["municipality"] == "RIO DE JANEIRO"
    assert company["registration_status"] == "Suspensa" and company["cnae_main_code"] == "4711302"
    assert company["share_capital_brl"] == "10000000000.00"      # 11 digits before decimal: must not false-positive privacy gate
    assert len(company["partners"]) == 1 and company["partners"][0]["partner_document"] == "***777888**"


def test_extra_cnpjs_respects_profile_without_partners(v2_engine, suppliers, release, tmp_path):
    out_path = tmp_path / "extra_no_partners.json"
    result = loader.load_rfb(
        v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(partners=False),
        cnpj_prefix="999", extra_cnpjs=[fx.NOT_A_SUPPLIER], extra_out=out_path,
    )
    assert result.ok, result.error
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["partners_included"] is False and payload["companies"][0]["partners"] == []


def test_extra_company_masks_cpf_in_names_and_drops_full_cpf_partner_document(v2_engine, suppliers, tmp_path):
    empresas = fx.EMPRESAS + [fx.empresa("99900030", "ZZTEST EXTRA MEI 12345678901", "2135", "1000,00", "01")]
    estabelecimentos = fx.ESTABELECIMENTOS + [
        fx.estabelecimento("99900030", "0001", "00", "1", "02", "20220101", "20220101", "4711302", uf="SP", municipio="7107"),
    ]
    socios = fx.SOCIOS + [fx.socio("99900030", "2", "ZZTEST SOCIO 999.000.000-77", "12345678901", "49", "20220101")]
    release = fx.make_release_dir(tmp_path / "mei", empresas=empresas, estabelecimentos=estabelecimentos, socios=socios)
    out_path = tmp_path / "extra_mei.json"

    result = loader.load_rfb(
        v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(), cnpj_prefix="999",
        extra_cnpjs=["99900030000100"], extra_out=out_path,
    )
    assert result.ok, result.error
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    company = payload["companies"][0]
    assert company["legal_name"] == "ZZTEST EXTRA MEI"
    assert company["partners"][0]["partner_name"] == "ZZTEST SOCIO"
    assert company["partners"][0]["partner_document"] is None
    raw = out_path.read_text(encoding="utf-8")
    assert "12345678901" not in raw and "999.000.000-77" not in raw


def test_privacy_gate_fails_before_writing_extra_file_when_added_company_leaks_cpf(v2_engine, tmp_path, monkeypatch):
    # Only a clean supplier in the DB, while the added non-supplier company carries an unmasked CPF when masking regresses.
    with v2_engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
            "VALUES ('cnpj:99900001000101', '99900001000101', 'company', 'ZZTEST CONSTRUTORA')"))
    empresas = [
        fx.empresa("99900001", "ZZTEST CONSTRUTORA LTDA", "2062", "150000,50", "05"),
        fx.empresa("99900031", "ZZTEST EXTRA MEI 12345678901", "2135", "100,00", "01"),
    ]
    estabelecimentos = [
        fx.estabelecimento("99900001", "0001", "01", "1", "02", "20220315", "20220315", "4120400"),
        fx.estabelecimento("99900031", "0001", "00", "1", "02", "20220101", "20220101", "4711302"),
    ]
    release = fx.make_release_dir(tmp_path / "rel", empresas=empresas, estabelecimentos=estabelecimentos, socios=fx.SOCIOS[:1])
    out_path = tmp_path / "must_not_exist.json"

    monkeypatch.setattr(loader, "mask_cpf_runs", lambda raw: raw)
    result = loader.load_rfb(
        v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(), cnpj_prefix="999",
        extra_cnpjs=["99900031000100"], extra_out=out_path,
    )
    assert result.status == "error" and "PrivacyGateError" in result.error
    assert not out_path.exists()
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 0


def test_write_extra_output_refuses_unmasked_partner_document_before_creating_file(tmp_path):
    out_path = tmp_path / "blocked.json"
    bad_payload = {
        "snapshot": SNAP,
        "partners_included": True,
        "companies": [{
            "cnpj": fx.NOT_A_SUPPLIER, "cnpj_basico": "99900009", "legal_name": "ZZTEST OK LTDA",
            "legal_nature_code": "2062", "legal_nature": "Sociedade Empresária Limitada",
            "share_capital_brl": "10.00", "company_size_code": "05", "company_size": "Demais",
            "is_headquarters": True, "registration_status_code": "02", "registration_status": "Ativa",
            "registration_status_date": "2020-01-01", "opening_date": "2020-01-01",
            "cnae_main_code": "4711301", "cnae_main": "Hipermercados", "cnae_secondary_codes": [],
            "uf": "PI", "municipality_code": "1219", "municipality": "TERESINA",
            "partners": [{
                "partner_kind": "natural_person", "partner_name": "ZZTEST SOCIO",
                "partner_name_norm": "ZZTEST SOCIO", "partner_document": "12345678901",
                "qualification_code": "49", "qualification": "Sócio-Administrador", "entry_date": None,
            }],
        }],
        "not_found": [],
    }
    with pytest.raises(loader.PrivacyGateError):
        loader.write_extra_output(out_path, bad_payload)
    assert not out_path.exists()


def test_extra_cnpjs_file_parses_comments_formatting_and_deduplicates(tmp_path):
    cnpjs_file = tmp_path / "extra_cnpjs.txt"
    cnpjs_file.write_text("# operator list\n\n99.900.009/0001-00\n99900009000100\n99900020000111  # comment\n", encoding="utf-8")
    assert loader.read_extra_cnpjs_file(cnpjs_file) == ["99900009000100", "99900020000111"]


def test_extra_out_inside_repository_is_refused_before_touching_database(v2_engine, suppliers, release):
    inside = loader.Path(loader.__file__).resolve().parent / "must_not_write.json"
    with pytest.raises(ValueError, match="outside the repository"):
        loader.load_rfb(
            v2_engine, loader.LocalRelease(release), snapshot=SNAP, profile=_profile(),
            cnpj_prefix="999", extra_cnpjs=[fx.NOT_A_SUPPLIER], extra_out=inside,
        )
    assert not inside.exists()
    assert _rows(v2_engine, "SELECT count(*) AS n FROM supplier_registry")[0]["n"] == 0


def test_load_from_share_writes_extra_file_and_cleans_cache_on_success(v2_engine, suppliers, tmp_path, release):
    import stat
    share, client = _share(tmp_path, release)
    cache = tmp_path / "cache"
    out_path = tmp_path / "share_extra.json"
    result = loader.load_from_share(
        v2_engine, share, client, snapshot="2026-10", profile=_profile(), cache_dir=cache,
        cnpj_prefix="999", snapshot_prefix="TEST-", extra_cnpjs=[fx.NOT_A_SUPPLIER], extra_out=out_path,
    )
    assert result.ok, result.error
    assert out_path.is_file() and stat.S_IMODE(out_path.stat().st_mode) == 0o600
    assert not any(cache.rglob("*.zip")) and not any(cache.rglob("*.part"))
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert [c["cnpj"] for c in payload["companies"]] == [fx.NOT_A_SUPPLIER]


# --- read-only candidate lookup by company name (--find-name) --------------------------------------------------

def test_find_candidates_returns_all_matches_with_status_municipality_and_masked_name(release):
    candidates = loader.find_candidates(loader.LocalRelease(release), ["ZZTEST OUTRA EMPRESA", "ZZTEST COMERCIO", "ZZTEST JOSE"])
    assert [(c.cnpj, c.legal_name, c.status, c.municipality, c.uf) for c in candidates] == [
        ("99900003000102", "ZZTEST COMERCIO SA", "Ativa", "BELO HORIZONTE", "MG"),
        (fx.SUPPLIER_BRANCH, "ZZTEST COMERCIO SA", "Suspensa", "RIO DE JANEIRO", "RJ"),
        (fx.SUPPLIER_MEI, "ZZTEST JOSE DA SILVA", "Baixada", "SAO PAULO", "SP"),
        (fx.NOT_A_SUPPLIER, 'ZZTEST OUTRA "EMPRESA" LTDA', "Ativa", "TERESINA", "PI"),
    ]


def test_find_name_cli_is_read_only_never_connects_to_db_and_prints_all_candidates(release, monkeypatch, capsys):
    def forbid_db(*args, **kwargs):
        raise AssertionError("--find-name must never connect to the database")
    monkeypatch.setattr(loader, "make_engine", forbid_db)

    rc = loader.main(["--dir", str(release), "--find-name", "ZZTEST"])
    assert rc == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "cnpj\tlegal_name\tstatus\tmunicipality\tuf"
    assert len(lines) == 7    # header + all 6 establishments across the 4 matching companies (never auto-selects)
    assert any(fx.NOT_A_SUPPLIER in line and "Ativa" in line and "TERESINA" in line for line in lines)
    assert all("12345678901" not in line for line in lines)


def test_find_name_on_webdav_share_only_downloads_empresas_estabelecimentos_and_municipios(tmp_path, release):
    log = []
    share, client = _share(tmp_path, release, log)
    cache = tmp_path / "cache"
    webdav = loader.WebDavRelease(client, share, "2026-10", cache)
    candidates = loader.find_candidates(webdav, ["ZZTEST OUTRA EMPRESA"])
    assert [c.cnpj for c in candidates] == [fx.NOT_A_SUPPLIER]
    downloaded = set(_gets(log))
    assert downloaded == {"Empresas0.zip", "Empresas1.zip", "Estabelecimentos0.zip", "Estabelecimentos1.zip", "Municipios.zip"}


def test_find_name_with_no_matching_company_skips_estabelecimentos_download(tmp_path, release):
    log = []
    share, client = _share(tmp_path, release, log)
    webdav = loader.WebDavRelease(client, share, "2026-10", tmp_path / "cache")
    assert loader.find_candidates(webdav, ["ZZTEST INEXISTENTE"]) == []
    assert set(_gets(log)) == {"Empresas0.zip", "Empresas1.zip", "Municipios.zip"}


@pytest.mark.parametrize("argv,expected_err", [
    (["--extra-cnpj", "99900009000100"], "--extra-out is required"),
    (["--extra-out", "/tmp/out.json"], "at least one extra CNPJ"),
    (["--extra-cnpj", "123", "--extra-out", "/tmp/out.json"], "14 digits"),
    (["--find-name", "   "], "letters or digits"),
    (["--find-name", "ZZTEST", "--extra-cnpj", "99900009000100", "--extra-out", "/tmp/out.json"], "cannot be combined"),
    (["--find-name", "ZZTEST", "--extra-out", "/tmp/out.json"], "cannot be combined"),
])
def test_the_cli_rejects_bad_extra_and_find_arguments_before_touching_the_database(argv, expected_err, monkeypatch, capsys):
    monkeypatch.setattr(loader, "make_engine", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("DB touched")))
    with pytest.raises(SystemExit) as exit_info:
        loader.main(argv)
    assert exit_info.value.code == 2
    assert expected_err in capsys.readouterr().err


def test_the_cli_rejects_empty_extra_cnpjs_file_and_in_repo_output_path(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(loader, "make_engine", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("DB touched")))
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("# only comments\n\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exit_info:
        loader.main(["--extra-cnpjs-file", str(empty_file), "--extra-out", str(tmp_path / "out.json")])
    assert exit_info.value.code == 2
    assert "has no CNPJs" in capsys.readouterr().err

    inside = loader.Path(loader.__file__).resolve().parent / "inside.json"
    with pytest.raises(SystemExit) as exit_info:
        loader.main(["--extra-cnpj", "99900009000100", "--extra-out", str(inside)])
    assert exit_info.value.code == 2
    assert "outside the repository" in capsys.readouterr().err
