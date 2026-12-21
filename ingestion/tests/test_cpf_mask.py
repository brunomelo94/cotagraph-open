"""Unit and real-PostgreSQL tests for keyed CPF mask hashing and QSA matching (ADR-032).

Synthetic data only: sentinel persons (`ZZTEST*`), sentinel suppliers (`999*`), snapshot `TEST-*`.
Asserts that no CPF digits, middle digits, masked documents, or secret keys are ever printed or logged.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import date

import pytest
from sqlalchemy import text

from pipelines.cpf_mask import (
    CPF_MASK_HMAC_ENV_VAR,
    LegislatorPartnerMatch,
    cpf_mask_hash_from_cpf,
    cpf_mask_hash_from_masked_doc,
    get_cpf_mask_hmac_key,
    match_legislator_partners,
    matches_partner_document,
    validate_hmac_key,
)
from tests.conftest import make_sentinel_person

TEST_KEY_A = "synthetic-test-hmac-key-alpha-0001"
TEST_KEY_B = "synthetic-test-hmac-key-bravo-0002"
SYNTH_CPF = "99941827355"
SYNTH_CPF_FORMATTED = "999.418.273-55"
SYNTH_MID = "418273"
SYNTH_MASK = "***418273**"
OTHER_MASK = "***729104**"


# ---- key loading and validation (pure) ----

def test_get_hmac_key_returns_none_when_unset_or_empty():
    assert get_cpf_mask_hmac_key({}) is None
    assert get_cpf_mask_hmac_key({CPF_MASK_HMAC_ENV_VAR: ""}) is None


def test_get_hmac_key_returns_utf8_bytes_when_valid():
    assert get_cpf_mask_hmac_key({CPF_MASK_HMAC_ENV_VAR: TEST_KEY_A}) == TEST_KEY_A.encode("utf-8")


@pytest.mark.parametrize("bad_secret", [
    "short-secret",
    "               ",
    "123456789012345",  # 15 bytes < 16
    b"too-short",
])
def test_validate_hmac_key_rejects_weak_secrets_without_leaking_them(bad_secret):
    with pytest.raises(ValueError) as exc_info:
        validate_hmac_key(bad_secret)
    needle = bad_secret.decode("utf-8") if isinstance(bad_secret, bytes) else bad_secret
    if needle.strip():
        assert needle not in str(exc_info.value)


# ---- keyed hashing and single-pair matching (pure) ----

def test_cpf_and_rfb_mask_produce_identical_64_hex_digest():
    h_raw = cpf_mask_hash_from_cpf(SYNTH_CPF, "Zztest José Ávila-Sá", TEST_KEY_A)
    h_fmt = cpf_mask_hash_from_cpf(SYNTH_CPF_FORMATTED, "  ZZTEST  JOSE AVILA SA ", TEST_KEY_A)
    h_mask = cpf_mask_hash_from_masked_doc(SYNTH_MASK, "ZZTEST JOSE AVILA SA", TEST_KEY_A)
    assert h_raw is not None
    assert re.fullmatch(r"[0-9a-f]{64}", h_raw)
    assert h_raw == h_fmt == h_mask


def test_digest_depends_on_secret_key_middle_digits_and_civil_name():
    base = cpf_mask_hash_from_cpf(SYNTH_CPF, "ZZTEST ALFA SILVA", TEST_KEY_A)
    diff_key = cpf_mask_hash_from_cpf(SYNTH_CPF, "ZZTEST ALFA SILVA", TEST_KEY_B)
    diff_mid = cpf_mask_hash_from_cpf("99972910455", "ZZTEST ALFA SILVA", TEST_KEY_A)
    diff_name = cpf_mask_hash_from_cpf(SYNTH_CPF, "ZZTEST BETA SILVA", TEST_KEY_A)
    same_mid_diff_outer = cpf_mask_hash_from_cpf("11141827399", "ZZTEST ALFA SILVA", TEST_KEY_A)
    assert base != diff_key
    assert base != diff_mid
    assert base != diff_name
    assert base == same_mid_diff_outer  # only positions 4-9 are hashed, matching RFB mask


@pytest.mark.parametrize("raw_cpf, name", [
    (None, "ZZTEST ALFA"),
    ("", "ZZTEST ALFA"),
    ("123456", "ZZTEST ALFA"),
    ("99906001000100", "ZZTEST ALFA"),  # 14-digit CNPJ
    ("00000000000", "ZZTEST ALFA"),     # all-zero placeholder
    (SYNTH_CPF, None),
    (SYNTH_CPF, "   "),
])
def test_cpf_mask_hash_from_cpf_returns_none_for_invalid_inputs(raw_cpf, name):
    assert cpf_mask_hash_from_cpf(raw_cpf, name, TEST_KEY_A) is None


@pytest.mark.parametrize("doc, name", [
    (None, "ZZTEST ALFA"),
    ("", "ZZTEST ALFA"),
    (SYNTH_CPF, "ZZTEST ALFA"),           # raw CPF rejected
    ("99906001", "ZZTEST ALFA"),          # 8-digit CNPJ root rejected
    ("99906001000100", "ZZTEST ALFA"),    # 14-digit CNPJ rejected
    ("***41827**", "ZZTEST ALFA"),        # only 5 digits
    ("**418273***", "ZZTEST ALFA"),       # wrong mask shape
    (SYNTH_MASK, None),
    (SYNTH_MASK, "   "),
])
def test_cpf_mask_hash_from_masked_doc_returns_none_for_non_mask_inputs(doc, name):
    assert cpf_mask_hash_from_masked_doc(doc, name, TEST_KEY_A) is None


def test_matches_partner_document_constant_time_checks():
    stored = cpf_mask_hash_from_cpf(SYNTH_CPF, "Zztest Maria Ávila", TEST_KEY_A)
    assert matches_partner_document(stored, SYNTH_MASK, "ZZTEST MARIA AVILA", TEST_KEY_A) is True
    assert matches_partner_document(stored, OTHER_MASK, "ZZTEST MARIA AVILA", TEST_KEY_A) is False
    assert matches_partner_document(stored, SYNTH_MASK, "ZZTEST OUTRA PESSOA", TEST_KEY_A) is False
    assert matches_partner_document(stored, SYNTH_MASK, "ZZTEST MARIA AVILA", TEST_KEY_B) is False
    assert matches_partner_document(None, SYNTH_MASK, "ZZTEST MARIA AVILA", TEST_KEY_A) is False
    assert matches_partner_document("not-a-hash", SYNTH_MASK, "ZZTEST MARIA AVILA", TEST_KEY_A) is False
    assert matches_partner_document(stored, None, "ZZTEST MARIA AVILA", TEST_KEY_A) is False
    assert matches_partner_document(stored, SYNTH_CPF, "ZZTEST MARIA AVILA", TEST_KEY_A) is False


def test_pure_functions_never_log_or_print_digits_or_secret(capsys, caplog):
    with caplog.at_level(logging.DEBUG):
        stored = cpf_mask_hash_from_cpf(SYNTH_CPF, "ZZTEST SILENT CHECK", TEST_KEY_A)
        assert matches_partner_document(stored, SYNTH_MASK, "ZZTEST SILENT CHECK", TEST_KEY_A) is True
        assert matches_partner_document(stored, OTHER_MASK, "ZZTEST SILENT CHECK", TEST_KEY_A) is False
    captured = capsys.readouterr()
    combined = captured.out + captured.err + caplog.text
    for forbidden in (SYNTH_CPF, SYNTH_MID, SYNTH_MASK, OTHER_MASK, TEST_KEY_A):
        assert forbidden not in combined


# ---- real PostgreSQL matching tests (synthetic sentinels) ----

def _seed_supplier(conn, cnpj: str, name: str) -> int:
    return conn.execute(text(
        "INSERT INTO supplier (natural_key, cnpj, kind, canonical_name) "
        "VALUES (:nk, :c, 'company', :n) RETURNING id"
    ), {"nk": f"cnpj:{cnpj}", "c": cnpj, "n": name}).scalar_one()


def _seed_partner(conn, supplier_id: int, *, kind: str, name: str, doc: str | None,
                  qualification: str | None = "Sócio", entry_date: date | None = date(2095, 1, 10),
                  snapshot: str = "TEST-2099-11", tag: str = "p") -> int:
    row_hash = hashlib.sha256(f"{snapshot}|{supplier_id}|{tag}".encode()).hexdigest()
    return conn.execute(text(
        "INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, "
        "partner_document, qualification, entry_date, snapshot, source_row_hash) "
        "VALUES (:s, :k, :n, :n, :d, :q, :e, :snap, :h) RETURNING id"
    ), {"s": supplier_id, "k": kind, "n": name, "d": doc, "q": qualification, "e": entry_date,
        "snap": snapshot, "h": row_hash}).scalar_one()


def test_match_legislator_partners_confirms_matches_refutes_homonyms_and_marks_unverified(
    v2_engine, capsys, caplog,
):
    dep_match_id = make_sentinel_person(
        v2_engine, "ZZTEST PARLAMENTAR UM", date(1900, 1, 1),
        cpf_mask_hash=cpf_mask_hash_from_cpf(SYNTH_CPF, "ZZTEST PARLAMENTAR UM", TEST_KEY_A),
    )
    sen_no_cpf_id = make_sentinel_person(
        v2_engine, "ZZTEST SENADOR SEM CPF", date(1900, 1, 2),
        cpf_mask_hash=None,
    )
    dep_other_id = make_sentinel_person(
        v2_engine, "ZZTEST OUTRO PARLAMENTAR", date(1900, 1, 3),
        cpf_mask_hash=cpf_mask_hash_from_cpf("99955566677", "ZZTEST OUTRO PARLAMENTAR", TEST_KEY_A),
    )

    with v2_engine.begin() as conn:
        sup_a = _seed_supplier(conn, "99971001000100", "ZZTEST EMPRESA ALFA LTDA")
        sup_b = _seed_supplier(conn, "99971002000100", "ZZTEST EMPRESA BETA LTDA")
        # 1. True match: same civil name + same 6 middle digits
        p_confirmed = _seed_partner(
            conn, sup_a, kind="natural_person", name="ZZTEST PARLAMENTAR UM",
            doc=SYNTH_MASK, qualification="Sócio-Administrador", entry_date=date(2094, 5, 1),
            snapshot="TEST-2099-11", tag="confirmed",
        )
        # 2. Pure homonym: same civil name, DIFFERENT 6 middle digits
        p_homonym = _seed_partner(
            conn, sup_b, kind="natural_person", name="ZZTEST PARLAMENTAR UM",
            doc=OTHER_MASK, qualification="Sócio", entry_date=date(2093, 2, 1),
            snapshot="TEST-2099-11", tag="homonym",
        )
        # 3. Unverified: Senado-only person (no cpf_mask_hash)
        p_sen = _seed_partner(
            conn, sup_a, kind="natural_person", name="ZZTEST SENADOR SEM CPF",
            doc="***111222**", snapshot="TEST-2099-11", tag="senator",
        )
        # 4. Unverified: partner without masked document
        p_null_doc = _seed_partner(
            conn, sup_b, kind="natural_person", name="ZZTEST OUTRO PARLAMENTAR",
            doc=None, snapshot="TEST-2099-11", tag="null-doc",
        )
        # 5. Ignored kinds: foreign and legal_entity must never be matched as natural_person
        _seed_partner(
            conn, sup_a, kind="foreign", name="ZZTEST PARLAMENTAR UM",
            doc=SYNTH_MASK, snapshot="TEST-2099-11", tag="foreign",
        )
        _seed_partner(
            conn, sup_b, kind="legal_entity", name="ZZTEST PARLAMENTAR UM",
            doc="99971002", snapshot="TEST-2099-11", tag="legal",
        )

    with caplog.at_level(logging.DEBUG), v2_engine.connect() as conn:
        # Default: only confirmed matches
        confirmed = match_legislator_partners(conn, TEST_KEY_A, snapshot="TEST-2099-11")
        assert confirmed == [
            LegislatorPartnerMatch(
                person_id=dep_match_id,
                civil_name_norm="ZZTEST PARLAMENTAR UM",
                display_name="ZZTEST PARLAMENTAR UM",
                supplier_id=sup_a,
                supplier_partner_id=p_confirmed,
                qualification="Sócio-Administrador",
                entry_date=date(2094, 5, 1),
                snapshot="TEST-2099-11",
                status="matched",
            ),
        ]

        # Including mismatches and unverified returns all 4 natural_person candidates with exact statuses
        all_candidates = match_legislator_partners(
            conn, TEST_KEY_A, snapshot="TEST-2099-11",
            include_mismatches=True, include_unverified=True,
        )
        by_partner = {m.supplier_partner_id: (m.person_id, m.status) for m in all_candidates}
        assert by_partner == {
            p_confirmed: (dep_match_id, "matched"),
            p_homonym: (dep_match_id, "mismatch"),
            p_sen: (sen_no_cpf_id, "unverified"),
            p_null_doc: (dep_other_id, "unverified"),
        }

        # Filters: person_id and supplier_id
        assert len(match_legislator_partners(conn, TEST_KEY_A, person_id=dep_match_id, supplier_id=sup_a)) == 1
        assert match_legislator_partners(conn, TEST_KEY_A, person_id=dep_match_id, supplier_id=sup_b) == []

        # Wrong key yields zero matches (all present pairs become mismatches)
        assert match_legislator_partners(conn, TEST_KEY_B, snapshot="TEST-2099-11") == []

    # Never log, print, or expose digits or secrets in returned objects
    captured = capsys.readouterr()
    rendered = captured.out + captured.err + caplog.text + repr(all_candidates)
    for forbidden in (SYNTH_CPF, SYNTH_MID, SYNTH_MASK, OTHER_MASK, "111222", "555666", TEST_KEY_A, TEST_KEY_B):
        assert forbidden not in rendered
