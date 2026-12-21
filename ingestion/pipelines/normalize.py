"""Pure normalisation helpers for the data-foundation-v2 loaders (no I/O).

- normalize_civil_name / tokens_match: the ADR-018 identity match keys.
- mask_cpf_runs: removes CPFs (11-digit runs, ###.###.###-##) that MEI business names embed.
- clean_supplier_name: removes CNPJ/codes glued to supplier names (quality audit §4) and CPFs.
- parse_amount / parse_source_date: strict, signed money and DATE parsing (ADR-019).
- parse_birth_date: birth dates (plausible range 1900-01-01..today; not the expense-date window).
- normalize_photo_url: an official parliamentarian photo URL (https, *.leg.br only), else None.
- parse_brl_comma: decimal-comma reais as the CGU files write them (never parse_amount there).
- row_hash / RowHasher: source_row_hash with per-file ordinals for identical lines.
- cpf_hash: Controller R1 - hash CPFs to avoid storing them.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Mapping, Sequence
from urllib.parse import urlsplit

NAME_STOPWORDS = frozenset({"DA", "DAS", "DE", "DO", "DOS", "E"})
MIN_SOURCE_YEAR = 1990
MAX_SOURCE_YEAR = 2100
MIN_BIRTH_DATE = date(1900, 1, 1)
MAX_MANDATE_DATE = date(2100, 12, 31)

_NON_ALNUM = re.compile(r"[^0-9A-Z]+")
_SPACES = re.compile(r"\s+")
# Leading runs of >= 4 digits (a glued CNPJ/code) and leading separators. "3M" survives.
_GLUED_PREFIX = re.compile(r"^(?:\d{4,}[\s\-./]*|[\s\-./_*]+)+")
_CENTS = Decimal("0.01")
# A standalone 11-digit run (not part of a longer number, so 14-digit CNPJs survive) or a
# formatted CPF. Formatted CNPJs (##.###.###/####-##) never match: their digit groups differ.
_CPF_RUN = re.compile(r"(?<![\d])(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?![\d])")
_HYPHEN_GAP = re.compile(r"(?:\s*-\s*){2,}")

# Decimal-comma BRL: optional sign, digits with optional dot thousands groups, optional ,d or ,dd.
_BRL_COMMA = re.compile(r"-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?")


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_civil_name(name: str | None) -> str:
    """Accent-free, upper-case, punctuation-free, single-spaced name (ADR-018 match key)."""
    if not name:
        return ""
    return _SPACES.sub(" ", _NON_ALNUM.sub(" ", strip_accents(name).upper())).strip()


def name_tokens(normalized: str) -> frozenset[str]:
    return frozenset(t for t in normalized.split() if t not in NAME_STOPWORDS)


def tokens_match(a: str, b: str) -> bool:
    """True when the smaller token set (>= 2 tokens) is contained in the larger one.

    Inputs are normalize_civil_name() outputs. Only ever used together with an equal
    birth date (ADR-018 rule c) or, for SIOP codes, with a mandate window and a single candidate (ADR-021) — tokens alone produce false friends.
    """
    ta, tb = name_tokens(a), name_tokens(b)
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(small) >= 2 and small <= big


def mask_cpf_runs(raw: str | None) -> str:
    """Remove every CPF from a name: standalone 11-digit runs and ###.###.###-## patterns.

    MEI supplier names embed the owner's CPF ("NAME 12345678901"); no raw CPF may be stored.
    14-digit CNPJs and other numbers are untouched. Leftover spaces and stray hyphens are tidied
    only when something was removed, so names without a CPF come back unchanged.
    """
    if not raw:
        return ""
    masked, count = _CPF_RUN.subn(" ", raw)
    if not count:
        return raw
    masked = _SPACES.sub(" ", masked)
    masked = _HYPHEN_GAP.sub(" - ", masked)
    return masked.strip(" -")


def clean_supplier_name(raw: str | None) -> str:
    """Strip CPFs, glued digits/hyphens, collapse whitespace, upper-case. Accents are kept."""
    if not raw:
        return ""
    text = mask_cpf_runs(unicodedata.normalize("NFC", raw)).strip()
    cleaned = _SPACES.sub(" ", _GLUED_PREFIX.sub("", text)).strip().upper()
    return cleaned or _SPACES.sub(" ", text).upper()


def parse_amount(raw: object) -> Decimal | None:
    """Signed BRL amount quantized to cents. None when blank; ValueError when unparseable.

    Accepts JSON numbers, '1.200,50' (Brazilian) and '1200.50' / '-2113.91' (dot decimal).
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)) and not isinstance(raw, bool):
        value = Decimal(str(raw))
    else:
        text = str(raw).strip()
        if not text:
            return None
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        try:
            value = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"unparseable amount: {raw!r}") from exc
    if not value.is_finite():
        raise ValueError(f"non-finite amount: {raw!r}")
    return value.quantize(_CENTS)


def parse_brl_comma(raw: object) -> Decimal | None:
    """Signed decimal-comma BRL ('87976,25', '-41,9', '1.234.567,89', '12') quantized to cents.

    None when blank; ValueError for anything else. A dot is always a thousands separator here, so
    dot-decimal text ('1200.50') is rejected instead of being misread - the CGU files are
    decimal-comma only, and parse_amount (which reads '1200.50' as dot-decimal) must never be
    used for them.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if not _BRL_COMMA.fullmatch(text):
        raise ValueError(f"not a decimal-comma BRL amount: {raw!r}")
    return Decimal(text.replace(".", "").replace(",", ".")).quantize(_CENTS)


def parse_source_date(raw: object) -> date | None:
    """ISO date (time part ignored). None when blank, unparseable or year outside [1990, 2100]."""
    if raw is None:
        return None
    text = str(raw).strip()[:10]
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    if not MIN_SOURCE_YEAR <= parsed.year <= MAX_SOURCE_YEAR:
        return None
    return parsed


MAX_PHOTO_URL_LENGTH = 500
PHOTO_HOST_SUFFIX = ".leg.br"  # camara.leg.br, senado.leg.br, legis.senado.leg.br: the official sources only


def normalize_photo_url(raw: object) -> str | None:
    """An official photo URL as the sources publish it, upgraded to https (the Senado still serves
    `http://`, which an https page would block as mixed content). None when blank, over-long, not an
    http(s) URL or not hosted under `.leg.br`: the URL is rendered in `<img src>`, so only the two
    official hosts are accepted (ADR-025)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or len(text) > MAX_PHOTO_URL_LENGTH:
        return None
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host.endswith(PHOTO_HOST_SUFFIX) or parts.username or parts.password:
        return None
    return parts._replace(scheme="https").geturl()


def parse_birth_date(raw: object) -> date | None:
    """ISO birth date (first 10 chars). None when blank, unparseable or outside 1900-01-01..today.

    Distinct from parse_source_date: expense dates are limited to [1990, 2100], which would
    discard most real birth dates (ADR-018 rules b/c need them).
    """
    if raw is None:
        return None
    text = str(raw).strip()[:10]
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    if not MIN_BIRTH_DATE <= parsed <= date.today():
        return None
    return parsed


def parse_mandate_date(raw: object) -> date | None:
    """ISO mandate/exercise date (first 10 chars). None when blank, unparseable or outside 1900..2100.

    Distinct from parse_source_date, whose 1990 lower bound is for expense dates only.
    """
    if raw is None:
        return None
    text = str(raw).strip()[:10]
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    if not MIN_BIRTH_DATE <= parsed <= MAX_MANDATE_DATE:
        return None
    return parsed


def csv_line_key(row: Mapping[str, str | None], fieldnames: Sequence[str]) -> str:
    return "\x1f".join((row.get(name) or "").strip() for name in fieldnames)


def json_line_key(record: Mapping[str, object]) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def row_hash(source_file: str, line_key: str, ordinal: int = 0) -> str:
    payload = f"{source_file}\x1e{line_key}"
    if ordinal:
        payload += f"\x1e#{ordinal}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RowHasher:
    """source_row_hash for one file: the n-th repeat of an identical line gets ordinal n."""

    def __init__(self, source_file: str):
        self.source_file = source_file
        self.duplicates = 0
        self._seen: dict[bytes, int] = {}

    def __call__(self, line_key: str) -> str:
        digest = hashlib.sha256(line_key.encode("utf-8")).digest()
        ordinal = self._seen.get(digest, 0)
        self._seen[digest] = ordinal + 1
        if ordinal:
            self.duplicates += 1
        return row_hash(self.source_file, line_key, ordinal)


def cpf_hash(raw: str | None) -> str | None:
    """Extract 11 digits and hash them with SHA-256. Returns None if invalid format/empty."""
    if not raw:
        return None
    digits = "".join(filter(str.isdigit, str(raw)))
    if len(digits) != 11:
        return None
    return hashlib.sha256(digits.encode("ascii")).hexdigest()
