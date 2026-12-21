"""Keyed HMAC hashing and QSA matching for legislators' 6 visible CPF digits (ADR-032).

Compares positions 4-9 of a legislator's 11-digit CPF (published by the Câmara Open Data API)
against the Receita Federal's masked partner document (`***dddddd**` in `supplier_partner`)
without ever storing, logging, or printing raw CPF digits or the HMAC secret.

Canonical payload (UTF-8, domain- and version-separated):
    "cotagraph:cpf_mask:v1\\x1f<middle6>\\x1f<civil_name_norm>"
Digest: HMAC-SHA256 using `CPF_MASK_HMAC_KEY` from the local environment (never committed,
never passed to PostgreSQL).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal, Mapping

from sqlalchemy import text
from sqlalchemy.engine import Connection

from pipelines.normalize import normalize_civil_name

CPF_MASK_HMAC_ENV_VAR = "CPF_MASK_HMAC_KEY"
MIN_HMAC_KEY_BYTES = 16
_HMAC_DOMAIN = "cotagraph:cpf_mask:v1"
_RFB_MASK_RE = re.compile(r"^\*\*\*(?P<mid>[0-9]{6})\*\*$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

MatchStatus = Literal["matched", "mismatch", "unverified"]


@dataclass(frozen=True)
class LegislatorPartnerMatch:
    """Non-PII match result between a `person` and a natural-person `supplier_partner` row.

    Deliberately excludes `partner_document`, raw/middle CPF digits, the digest, and the secret
    so callers cannot accidentally print or log digits.
    """

    person_id: int
    civil_name_norm: str
    display_name: str
    supplier_id: int
    supplier_partner_id: int
    qualification: str | None
    entry_date: date | None
    snapshot: str
    status: MatchStatus


def validate_hmac_key(secret: str | bytes) -> bytes:
    """Validate and normalise an HMAC secret key without echoing its value on failure."""
    if isinstance(secret, str):
        if not secret.strip():
            raise ValueError(f"{CPF_MASK_HMAC_ENV_VAR} must be at least {MIN_HMAC_KEY_BYTES} non-whitespace bytes")
        key_bytes = secret.encode("utf-8")
    elif isinstance(secret, (bytes, bytearray)):
        key_bytes = bytes(secret)
        if not key_bytes.strip():
            raise ValueError(f"{CPF_MASK_HMAC_ENV_VAR} must be at least {MIN_HMAC_KEY_BYTES} non-whitespace bytes")
    else:
        raise TypeError("HMAC secret must be str or bytes")
    if len(key_bytes) < MIN_HMAC_KEY_BYTES:
        raise ValueError(
            f"{CPF_MASK_HMAC_ENV_VAR} must be at least {MIN_HMAC_KEY_BYTES} bytes "
            "(generate with `openssl rand -hex 32`)"
        )
    return key_bytes


def get_cpf_mask_hmac_key(env: Mapping[str, str] | None = None) -> bytes | None:
    """Read `CPF_MASK_HMAC_KEY` from the environment; None when unset or empty, ValueError if weak."""
    source = os.environ if env is None else env
    raw = source.get(CPF_MASK_HMAC_ENV_VAR)
    if raw is None or raw == "":
        return None
    return validate_hmac_key(raw)


def _compute_hmac(middle_digits: str, civil_name: str | None, key_bytes: bytes) -> str | None:
    name_norm = normalize_civil_name(civil_name)
    if not name_norm:
        return None
    payload = f"{_HMAC_DOMAIN}\x1f{middle_digits}\x1f{name_norm}".encode("utf-8")
    return hmac.new(key_bytes, payload, hashlib.sha256).hexdigest()


def cpf_mask_hash_from_cpf(
    raw_cpf: str | None,
    civil_name: str | None,
    secret: str | bytes,
) -> str | None:
    """Compute the keyed HMAC-SHA256 of positions 4-9 of an 11-digit CPF + normalised civil name."""
    key_bytes = validate_hmac_key(secret)
    if not raw_cpf:
        return None
    digits = "".join(ch for ch in str(raw_cpf) if ch.isdigit())
    if len(digits) != 11 or digits == "0" * 11:
        return None
    return _compute_hmac(digits[3:9], civil_name, key_bytes)


def cpf_mask_hash_from_masked_doc(
    partner_document: str | None,
    partner_name: str | None,
    secret: str | bytes,
) -> str | None:
    """Compute the keyed HMAC-SHA256 from an RFB masked partner document (`***dddddd**`) + name."""
    key_bytes = validate_hmac_key(secret)
    if not partner_document:
        return None
    match = _RFB_MASK_RE.fullmatch(str(partner_document).strip())
    if match is None:
        return None
    return _compute_hmac(match.group("mid"), partner_name, key_bytes)


def matches_partner_document(
    person_cpf_mask_hash: str | None,
    partner_document: str | None,
    partner_name: str | None,
    secret: str | bytes,
) -> bool:
    """Constant-time check whether a stored `person.cpf_mask_hash` matches a masked QSA document + name."""
    key_bytes = validate_hmac_key(secret)
    if not person_cpf_mask_hash or not _HEX64_RE.fullmatch(person_cpf_mask_hash):
        return False
    candidate = cpf_mask_hash_from_masked_doc(partner_document, partner_name, key_bytes)
    if candidate is None:
        return False
    return hmac.compare_digest(person_cpf_mask_hash, candidate)


def match_legislator_partners(
    conn: Connection,
    secret: str | bytes,
    *,
    person_id: int | None = None,
    supplier_id: int | None = None,
    snapshot: str | None = None,
    include_mismatches: bool = False,
    include_unverified: bool = False,
) -> list[LegislatorPartnerMatch]:
    """Match legislators (`person`) against natural-person QSA partners (`supplier_partner`).

    Joins on normalised civil name in PostgreSQL and verifies the keyed HMAC of
    `(partner_document, partner_name_norm)` in Python using constant-time comparison so
    `CPF_MASK_HMAC_KEY` never leaves Python or enters database logs.

    Returns only `status == "matched"` rows by default; pass `include_mismatches=True` and/or
    `include_unverified=True` to inspect refuted homonyms or unverified (e.g. Senado-only) pairs.
    """
    key_bytes = validate_hmac_key(secret)
    clauses = ["sp.partner_kind = 'natural_person'"]
    params: dict[str, object] = {}
    if person_id is not None:
        clauses.append("p.id = :person_id")
        params["person_id"] = person_id
    if supplier_id is not None:
        clauses.append("sp.supplier_id = :supplier_id")
        params["supplier_id"] = supplier_id
    if snapshot is not None:
        clauses.append("sp.snapshot = :snapshot")
        params["snapshot"] = snapshot

    rows = conn.execute(text(f"""
        SELECT p.id AS person_id,
               p.civil_name_norm,
               p.display_name,
               p.cpf_mask_hash,
               sp.id AS supplier_partner_id,
               sp.supplier_id,
               sp.partner_name_norm,
               sp.partner_document,
               sp.qualification,
               sp.entry_date,
               sp.snapshot
        FROM person p
        JOIN supplier_partner sp ON sp.partner_name_norm = p.civil_name_norm
        WHERE {' AND '.join(clauses)}
        ORDER BY p.id, sp.supplier_id, sp.id
    """), params).all()

    results: list[LegislatorPartnerMatch] = []
    for row in rows:
        if row.cpf_mask_hash is None or row.partner_document is None:
            status: MatchStatus = "unverified"
        else:
            candidate = cpf_mask_hash_from_masked_doc(row.partner_document, row.partner_name_norm, key_bytes)
            if candidate is None:
                status = "unverified"
            elif hmac.compare_digest(row.cpf_mask_hash, candidate):
                status = "matched"
            else:
                status = "mismatch"

        if status == "mismatch" and not include_mismatches:
            continue
        if status == "unverified" and not include_unverified:
            continue

        results.append(LegislatorPartnerMatch(
            person_id=row.person_id,
            civil_name_norm=row.civil_name_norm,
            display_name=row.display_name,
            supplier_id=row.supplier_id,
            supplier_partner_id=row.supplier_partner_id,
            qualification=row.qualification,
            entry_date=row.entry_date,
            snapshot=row.snapshot,
            status=status,
        ))
    return results
