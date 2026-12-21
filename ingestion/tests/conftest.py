"""Shared fixtures for the data-foundation-v2 tests (spec 2026-10-07, Phases 1 and 2).

Real PostgreSQL, no mocking. v2 tests work only on sentinel data:
- person.civil_name_norm starts with 'ZZTEST' (birth dates 1900-01-0x, cpf_hash of 999000000xx)
- person_identity.source_id / mandate.house_member_id / identity_review.source_id start with '999'
- supplier: cnpj starts with '999', natural_key contains 'ZZTEST', or mandate_id is a sentinel mandate
- quota_expense.source_file and dataset_partition.partition_key start with 'TEST-'
- author.siop_code starts with '999' or '-999' (collective codes come from SENTINEL_AUTHOR_RULES);
  the seeded unknown author 'S/I' may be upserted with its own values but never changed
- amendment.year = 2099; amendment_payment.source_file and amendment_convenio.source_file start with 'TEST-'
- supplier_registry / supplier_partner / registry_lookup rows: snapshot starts with 'TEST-' (the RFB loader
  replaces only the rows of its own scope, sentinel or real: rfb_cnpj_loader.snapshot_scope)
- supplier natural_key 'individual:author:<id>' of a sentinel author is sentinel
`v2_engine` deletes sentinel rows before and after each test and fails the test if any
non-sentinel row changed (counts and content checksums).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://cotagraph:localdev_only@postgres:5432/cotagraph"
)
FIXTURES = Path(__file__).parent / "fixtures"

SENTINEL_MANDATES = "SELECT id FROM mandate WHERE house_member_id LIKE '999%'"
SENTINEL_PERSONS = "SELECT id FROM person WHERE civil_name_norm LIKE 'ZZTEST%'"
SENTINEL_AUTHOR = "(siop_code LIKE '999%' OR siop_code LIKE '-999%')"
SENTINEL_AUTHORS = f"SELECT id FROM author WHERE {SENTINEL_AUTHOR}"
REAL_SUPPLIER = (
    "natural_key NOT LIKE '%ZZTEST%' AND (cnpj IS NULL OR cnpj NOT LIKE '999%') "
    f"AND (mandate_id IS NULL OR mandate_id NOT IN ({SENTINEL_MANDATES})) "
    f"AND natural_key NOT IN (SELECT 'individual:author:' || id FROM author WHERE {SENTINEL_AUTHOR})"
)
REAL_SNAPSHOT_SQL = {
    "person": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, civil_name_norm, birth_date, cpf_hash, "
        "coalesce(cpf_mask_hash, '')), ';' ORDER BY id), '')) FROM person WHERE civil_name_norm NOT LIKE 'ZZTEST%'"
    ),
    "person_identity": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', source, source_id, person_id, confidence), "
        "';' ORDER BY id), '')) FROM person_identity WHERE source_id NOT LIKE '999%'"
    ),
    "mandate": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, person_id, house, house_member_id, "
        "legislature, party, uf, coalesce(display_name, '')), ';' ORDER BY id), '')) "
        "FROM mandate WHERE house_member_id NOT LIKE '999%'"
    ),
    "author": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, kind, coalesce(siop_code, ''), "
        "coalesce(person_id::text, ''), coalesce(house, ''), display_name, coalesce(uf, '')), ';' ORDER BY id), '')) "
        f"FROM author WHERE siop_code IS NULL OR NOT {SENTINEL_AUTHOR}"
    ),
    "identity_review": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, source, source_id, "
        "array_to_string(candidate_person_ids, ','), reason, status, coalesce(note, '')), ';' ORDER BY id), '')) "
        "FROM identity_review WHERE source_id NOT LIKE '999%'"
    ),
    "supplier": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', natural_key, kind, canonical_name, "
        "array_to_string(aliases, ','), coalesce(legal_nature, ''), coalesce(uf, ''), coalesce(municipality, '')), "
        f"';' ORDER BY id), '')) FROM supplier WHERE {REAL_SUPPLIER}"
    ),
    "quota_expense": (
        "SELECT count(*), coalesce(sum(net_brl), 0), md5(coalesce(string_agg(concat_ws('|', id, "
        "source_row_hash, net_brl, coalesce(mandate_id::text, ''), supplier_id), ';' ORDER BY id), '')) "
        "FROM quota_expense WHERE source_file NOT LIKE 'TEST-%'"
    ),
    "dataset_partition": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, source, partition_key, "
        "source_rows, persisted_rows, coalesce(source_sum_brl::text, ''), coalesce(persisted_sum_brl::text, ''), "
        "profile, status), ';' ORDER BY id), '')) FROM dataset_partition WHERE partition_key NOT LIKE 'TEST-%'"
    ),
    "amendment": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, code, type, author_id, year, "
        "coalesce(function, ''), coalesce(locality, '')), ';' ORDER BY id), '')) FROM amendment WHERE year <> 2099"
    ),
    "amendment_payment": (
        "SELECT count(*), coalesce(sum(value_brl), 0), md5(coalesce(string_agg(concat_ws('|', id, source_row_hash, "
        "value_brl, amendment_id, beneficiary_supplier_id), ';' ORDER BY id), '')) "
        "FROM amendment_payment WHERE source_file NOT LIKE 'TEST-%'"
    ),
    "amendment_convenio": (
        "SELECT count(*), coalesce(sum(value_brl), 0), md5(coalesce(string_agg(concat_ws('|', id, source_row_hash, "
        "convenio_number, value_brl, amendment_id, coalesce(convenente_supplier_id::text, '')), ';' ORDER BY id), '')) "
        "FROM amendment_convenio WHERE source_file NOT LIKE 'TEST-%'"
    ),
    "supplier_registry": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', supplier_id, source_row_hash, snapshot), "
        "';' ORDER BY supplier_id), '')) FROM supplier_registry WHERE snapshot NOT LIKE 'TEST-%'"
    ),
    "supplier_partner": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', id, source_row_hash, snapshot), "
        "';' ORDER BY id), '')) FROM supplier_partner WHERE snapshot NOT LIKE 'TEST-%'"
    ),
    "registry_lookup": (
        "SELECT count(*), md5(coalesce(string_agg(concat_ws('|', snapshot, kind, code, label), "
        "';' ORDER BY snapshot, kind, code), '')) FROM registry_lookup WHERE snapshot NOT LIKE 'TEST-%'"
    ),
}


# Migration 016 (ADR-024): indicator view -> the key columns that may point at a deleted sentinel row.
INDICATOR_VIEW_KEYS = {
    "indicator_sobreposicao": ("supplier_id",),
    "indicator_autor_unico": ("supplier_id", "person_id"),
    "indicator_concentracao_autor": ("supplier_id", "person_id"),
    "indicator_concentracao_coletiva": ("supplier_id",),
    "indicator_cota_compartilhada": ("supplier_id",),
    "indicator_fora_da_uf": ("supplier_id", "person_id"),
    "indicator_recorrencia": ("supplier_id", "person_id"),
    "indicator_inicio_recente": ("supplier_id",),
    "indicator_dirigente_comum": ("supplier_id", "person_id"),
}


def stale_indicator_views(conn) -> list[str]:
    """Indicator views holding a row whose supplier or person no longer exists (a sentinel deleted by a test)."""
    stale = []
    for view, keys in INDICATOR_VIEW_KEYS.items():
        parents = {"supplier_id": "supplier", "person_id": "person"}
        orphan = " OR ".join(
            f"(i.{key} IS NOT NULL AND NOT EXISTS (SELECT 1 FROM {parents[key]} p WHERE p.id = i.{key}))"
            for key in keys)
        if conn.execute(text(f"SELECT EXISTS (SELECT 1 FROM {view} i WHERE {orphan})")).scalar_one():
            stale.append(view)
    return stale


def snapshot_real(engine) -> dict[str, tuple]:
    with engine.connect() as conn:
        return {name: tuple(conn.execute(text(sql)).one()) for name, sql in REAL_SNAPSHOT_SQL.items()}


def cleanup_v2_sentinels(engine) -> None:
    """Delete every sentinel row, children first, and refresh migration-012 MVs if they hold sentinel rows."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM supplier_partner WHERE snapshot LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM supplier_registry WHERE snapshot LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM registry_lookup WHERE snapshot LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM amendment_convenio WHERE source_file LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM amendment_payment WHERE source_file LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM amendment WHERE year = 2099"))
        conn.execute(text("DELETE FROM quota_expense WHERE source_file LIKE 'TEST-%'"))
        conn.execute(text("DELETE FROM dataset_partition WHERE partition_key LIKE 'TEST-%'"))
        conn.execute(text(f"DELETE FROM supplier WHERE NOT ({REAL_SUPPLIER})"))
        conn.execute(text(f"DELETE FROM author WHERE {SENTINEL_AUTHOR}"))
        conn.execute(text("DELETE FROM identity_review WHERE source_id LIKE '999%'"))
        conn.execute(text(
            f"DELETE FROM mandate WHERE house_member_id LIKE '999%' OR person_id IN ({SENTINEL_PERSONS})"
        ))
        conn.execute(text(
            f"DELETE FROM person_identity WHERE source_id LIKE '999%' OR person_id IN ({SENTINEL_PERSONS})"
        ))
        conn.execute(text("DELETE FROM person WHERE civil_name_norm LIKE 'ZZTEST%'"))
        if conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM supplier_totals st "
            "WHERE NOT EXISTS (SELECT 1 FROM supplier s WHERE s.id = st.supplier_id) "
            "OR st.natural_key LIKE '%ZZTEST%' OR (st.cnpj IS NOT NULL AND st.cnpj LIKE '999%'))"
        )).scalar_one():
            conn.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY supplier_totals"))
        if conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM person_current_mandate pcm "
            "WHERE NOT EXISTS (SELECT 1 FROM mandate m WHERE m.id = pcm.mandate_id) "
            "OR pcm.display_name LIKE 'ZZTEST%')"
        )).scalar_one():
            conn.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY person_current_mandate"))
        if conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM person_totals pt "
            "WHERE NOT EXISTS (SELECT 1 FROM person p WHERE p.id = pt.person_id))"
        )).scalar_one():
            conn.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY person_totals"))
        for view in stale_indicator_views(conn):   # after the views they read are fresh
            conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))


@pytest.fixture
def v2_engine():
    engine = create_engine(DATABASE_URL)
    cleanup_v2_sentinels(engine)
    before = snapshot_real(engine)
    try:
        yield engine
    finally:
        try:
            cleanup_v2_sentinels(engine)
            after = snapshot_real(engine)
            assert after == before, (
                f"REAL DATA MUTATED by a v2 test: {before} -> {after}. v2 tests must only touch "
                "sentinel rows (see tests/conftest.py docstring)."
            )
            with engine.connect() as conn:
                stale_suppliers = conn.execute(text(
                    "SELECT count(*) FROM supplier_totals WHERE natural_key LIKE '%ZZTEST%' "
                    "OR (cnpj IS NOT NULL AND cnpj LIKE '999%') "
                    "OR NOT EXISTS (SELECT 1 FROM supplier s WHERE s.id = supplier_totals.supplier_id)"
                )).scalar_one()
                assert stale_suppliers == 0, f"{stale_suppliers} sentinel rows left in supplier_totals"
                stale_views = stale_indicator_views(conn)
                assert not stale_views, f"sentinel rows left in {stale_views}"
        finally:
            engine.dispose()


def make_sentinel_person(engine, civil_name: str = "ZZTEST PESSOA", birth_date: date | None = None,
                         cpf_hash: str | None = None, cpf_mask_hash: str | None = None) -> int:
    # Already-normalised ASCII upper names only, so civil_name == normalize_civil_name(civil_name).
    assert re.fullmatch(r"ZZTEST[A-Z ]*", civil_name), civil_name
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO person (civil_name, civil_name_norm, display_name, birth_date, cpf_hash, cpf_mask_hash) "
            "VALUES (:n, :n, :n, :b, :cpf_hash, :cpf_mask_hash) RETURNING id"
        ), {"n": civil_name, "b": birth_date, "cpf_hash": cpf_hash, "cpf_mask_hash": cpf_mask_hash}).scalar_one()


def make_sentinel_mandate(engine, person_id: int, *, house: str, member_id: str, legislature: int,
                          start_date: date | None = None, end_date: date | None = None,
                          display_name: str | None = None) -> int:
    assert member_id.startswith("999"), member_id
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO mandate (person_id, house, house_member_id, legislature, start_date, end_date, display_name) "
            "VALUES (:p, :h, :m, :l, :s, :e, :d) RETURNING id"
        ), {"p": person_id, "h": house, "m": member_id, "l": legislature, "s": start_date, "e": end_date,
            "d": display_name}).scalar_one()


def make_sentinel_author(engine, siop_code: str, *, kind: str = "person_unresolved",
                         display_name: str = "ZZTEST AUTOR", uf: str | None = None,
                         person_id: int | None = None, house: str | None = None) -> int:
    assert siop_code.startswith(("999", "-999")), siop_code
    with engine.begin() as conn:
        return conn.execute(text(
            "INSERT INTO author (kind, siop_code, display_name, uf, person_id, house) "
            "VALUES (:k, :c, :d, :u, :p, :h) RETURNING id"
        ), {"k": kind, "c": siop_code, "d": display_name, "u": uf, "p": person_id, "h": house}).scalar_one()


def unknown_author_id(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT id FROM author WHERE siop_code = 'S/I'")).scalar_one()


def unidentified_supplier_id(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT id FROM supplier WHERE natural_key = 'unidentified'")).scalar_one()


def request_key(url: str, params: dict | None = None) -> str:
    return url if not params else f"{url}?{urlencode(sorted(params.items()))}"


class FixtureHttp:
    """HTTP boundary fake: serves committed JSON fixtures for exact (url, params) pairs.

    Route values are '<file under tests/fixtures>#<dot.separated.path>' (path optional).
    Unknown requests fail loudly, so a test can never reach the network.
    """

    def __init__(self, routes: dict[str, str]):
        self.routes = routes
        self.calls: list[str] = []

    def get_json(
        self,
        url: str,
        params: dict | None = None,
        *,
        use_cache: bool = True,
        refresh_cache: bool = False,
        redact: Any = None,
    ) -> Any:
        key = request_key(url, params)
        self.calls.append(key)
        if key not in self.routes:
            raise AssertionError(f"unexpected request in test: {key}")
        file_name, _, pointer = self.routes[key].partition("#")
        data = json.loads((FIXTURES / file_name).read_text(encoding="utf-8"))
        for part in filter(None, pointer.split(".")):
            data = data[part]
        if redact:
            data = redact(data)
        return data
