"""SIOP amendment-author codes -> author rows (ADR-018 rule 3 as amended by ADR-021).

Collective codes map by documented range: bancada (UF from the name), comissão, relator-geral,
and 'S/I' -> the unknown author seeded by migration 011. Every other integer code is a person
code, resolved to a person (never to a single mandate) in this order:
  0. an existing person_identity(siop, code) link (manual or earlier automatic links survive);
  1. exact normalised name (civil name, person display name or any mandate's parliamentary name)
     + a mandate in force on the proposal date of at least one of the code's emenda years
     (emendas to the budget of year Y are filed in October-November of Y-1: 1 November Y-1);
  2. the same with a name-token subset (>= 2 tokens).
One fitting person -> author kind deputy/senator (house = the house whose mandates cover most of
the code's years) and a person_identity(siop) link; several, or a name match outside every
window -> 'person_unresolved' + an open identity_review row. Nothing is merged under ambiguity.
'X (EX-PARLAMENTAR Y, ...)' names (successors indicating an ex-member's emendas, art. 78 LDO
2025) never name the code's holder: the plain names do; X is kept per payment row.
"""
from __future__ import annotations

import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Mapping, Sequence

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from pipelines.normalize import normalize_civil_name, tokens_match
from pipelines.partition_load import PartitionResult, ReconciliationError, log_partition
from pipelines.v2_schema import author

log = logging.getLogger("siop_authors")

UNKNOWN_AUTHOR_NAME = "SEM INFORMAÇÃO"
UF_BY_STATE = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM", "BAHIA": "BA", "CEARA": "CE",
    "DISTRITO FEDERAL": "DF", "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA", "MATO GROSSO": "MT",
    "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG", "PARA": "PA", "PARAIBA": "PB", "PARANA": "PR",
    "PERNAMBUCO": "PE", "PIAUI": "PI", "RIO DE JANEIRO": "RJ", "RIO GRANDE DO NORTE": "RN",
    "RIO GRANDE DO SUL": "RS", "RONDONIA": "RO", "RORAIMA": "RR", "SANTA CATARINA": "SC",
    "SAO PAULO": "SP", "SERGIPE": "SE", "TOCANTINS": "TO",
}
_BANCADA = re.compile(r"^BANCADA D[AEO]S? (?P<state>.+)$")
_EX_PARLAMENTAR = re.compile(r"^(?P<lead>.+?)\s*\(\s*EX-PARLAMENTAR\s+(?P<ex>[^,()]+)", re.IGNORECASE)
_TITLE = re.compile(r"^(?:DEP|DEPUTADO|DEPUTADA|SEN|SENADOR|SENADORA) ")
_INTEGER = re.compile(r"-?\d+")


def proposal_date(year: int) -> date:
    """Reference date of an emenda to the budget of `year`: filed in Oct-Nov of the year before."""
    return date(year - 1, 11, 1)


@dataclass(frozen=True)
class AuthorCodeRules:
    """Code ranges of the CGU file; tests inject sentinel ranges. Comissão codes run past the
    research's 5001-5037 / 6000-6014 (5038-5049 appear for committees created 2023-2026), so the
    blocks are 5001-5099 / 6000-6099: no person code lies there (snapshot 2026-10-01)."""
    bancada: tuple[tuple[int, int], ...] = ((7102, 7128),)
    comissao: tuple[tuple[int, int], ...] = ((5001, 5099), (6000, 6099))
    relator: frozenset[str] = frozenset({"8100", "-99"})
    unknown: frozenset[str] = frozenset({"S/I"})


DEFAULT_RULES = AuthorCodeRules()


def classify_author_code(code: str, rules: AuthorCodeRules = DEFAULT_RULES) -> str:
    """'unknown' | 'relator' | 'bancada' | 'comissao' | 'person' | 'invalid' (not an integer)."""
    code = code.strip()
    if code in rules.unknown:
        return "unknown"
    if code in rules.relator:
        return "relator"
    if not _INTEGER.fullmatch(code):
        return "invalid"
    number = int(code)
    if any(lo <= number <= hi for lo, hi in rules.bancada):
        return "bancada"
    if any(lo <= number <= hi for lo, hi in rules.comissao):
        return "comissao"
    return "person"


def looks_collective(name: str) -> bool:
    """Name sanity check against the code ranges (a new committee range would show up here)."""
    return normalize_civil_name(name).startswith(("COM ", "COMISSAO", "BANCADA", "RELATOR"))


def bancada_uf(name: str) -> str | None:
    match = _BANCADA.match(normalize_civil_name(name))
    return UF_BY_STATE.get(match.group("state")) if match else None


@dataclass(frozen=True)
class AuthorName:
    holder: str              # the code's holder as this row names it
    successor: str | None    # 'X' of 'X (EX-PARLAMENTAR Y, ...)': who indicated this payment


def parse_author_name(raw: str) -> AuthorName:
    name = " ".join((raw or "").split())
    match = _EX_PARLAMENTAR.match(name)
    if match:
        return AuthorName(match.group("ex").strip(), match.group("lead").strip())
    return AuthorName(name, None)


def siop_match_key(name: str) -> str:
    """normalize_civil_name without a leading 'DEP.'/'SEN.'-style title ('DR.' is part of names)."""
    return _TITLE.sub("", normalize_civil_name(name)).strip()


@dataclass
class AuthorObservation:
    """Everything the CGU rows say about one author code (built in the loader's scan pass)."""
    code: str
    plain_names: Counter = field(default_factory=Counter)
    ex_names: Counter = field(default_factory=Counter)
    latest: dict[str, date] = field(default_factory=dict)
    years: set[int] = field(default_factory=set)

    def observe(self, raw_name: str, amendment_year: int, payment_month: date) -> AuthorName:
        parsed = parse_author_name(raw_name)
        (self.ex_names if parsed.successor else self.plain_names)[parsed.holder] += 1
        if payment_month > self.latest.get(parsed.holder, date.min):
            self.latest[parsed.holder] = payment_month
        self.years.add(amendment_year)
        return parsed

    def names(self) -> list[str]:
        return sorted(set(self.plain_names) | set(self.ex_names))

    def display_name(self) -> str:
        """Newest plain name (then most rows, then alphabetical); ex-names only when no plain name."""
        pool = self.plain_names or self.ex_names
        return max(pool, key=lambda n: (self.latest.get(n, date.min), pool[n], n))


@dataclass(frozen=True)
class MandateWindow:
    mandate_id: int
    house: str
    start: date | None
    end: date | None

    def in_force(self, when: date) -> bool:
        return (self.start is None or self.start <= when) and (self.end is None or when <= self.end)


class PersonNameIndex:
    """Persons by every known name (civil, display, each mandate's parliamentary name), with
    their mandate windows."""

    def __init__(self, people: Iterable[tuple[int, str, str]],
                 mandates: Iterable[tuple[int, int, str, date | None, date | None, str | None]]):
        names: dict[int, set[str]] = defaultdict(set)
        for person_id, civil_norm, display_name in people:
            names[person_id].update({civil_norm, siop_match_key(display_name or "")})
        self.windows: dict[int, list[MandateWindow]] = defaultdict(list)
        for mandate_id, person_id, house, start, end, mandate_name in mandates:
            self.windows[person_id].append(MandateWindow(mandate_id, house, start, end))
            names[person_id].add(siop_match_key(mandate_name or ""))
        self._keys = {pid: frozenset(k for k in keys if k) for pid, keys in names.items()}
        self._by_key: dict[str, set[int]] = defaultdict(set)
        for person_id, keys in self._keys.items():
            for key in keys:
                self._by_key[key].add(person_id)

    @classmethod
    def from_db(cls, conn: Connection) -> "PersonNameIndex":
        people = conn.execute(text("SELECT id, civil_name_norm, display_name FROM person")).all()
        mandates = conn.execute(text(
            "SELECT id, person_id, house, start_date, end_date, display_name FROM mandate")).all()
        return cls(people, mandates)

    def exact(self, key: str) -> set[int]:
        return set(self._by_key.get(key, ()))

    def token(self, key: str) -> set[int]:
        return {pid for pid, keys in self._keys.items() if any(tokens_match(key, k) for k in keys)}

    def house_for_years(self, person_id: int, years: Iterable[int]) -> str | None:
        """House whose mandates are in force on the proposal date of most of `years`; ties -> the
        house of the latest covered year. None when no year is covered (outside every window)."""
        covered: Counter = Counter()
        latest: dict[str, int] = {}
        for year in sorted(set(years)):
            when = proposal_date(year)
            for house in {w.house for w in self.windows.get(person_id, ()) if w.in_force(when)}:
                covered[house] += 1
                latest[house] = year
        if not covered:
            return None
        return max(covered, key=lambda h: (covered[h], latest[h]))

    def person_in_force(self, name: str, when: date) -> int | None:
        """The one person with this exact name and a mandate in force at `when` (else None)."""
        fitting = [pid for pid in self.exact(siop_match_key(name))
                   if any(w.in_force(when) for w in self.windows.get(pid, ()))]
        return fitting[0] if len(fitting) == 1 else None


@dataclass(frozen=True)
class PersonResolution:
    person_id: int | None
    house: str | None
    confidence: str | None
    method: str
    candidates: tuple[int, ...] = ()
    review_reason: str | None = None


def resolve_person_code(obs: AuthorObservation, index: PersonNameIndex,
                        linked_person: int | None = None) -> PersonResolution:
    if linked_person is not None:
        house = index.house_for_years(linked_person, obs.years)
        if house is not None:
            return PersonResolution(linked_person, house, None, "siop_identity")
        return PersonResolution(None, None, None, "siop_identity", (linked_person,), "linked_person_outside_window")
    keys = {siop_match_key(n) for n in obs.names()} - {""}
    steps = (("exact", "siop_name_window", index.exact), ("token", "siop_name_tokens_window", index.token))
    for confidence, method, finder in steps:
        found = set().union(*(finder(k) for k in keys)) if keys else set()
        if not found:
            continue
        fitting = sorted(p for p in found if index.house_for_years(p, obs.years) is not None)
        if len(fitting) == 1:
            return PersonResolution(fitting[0], index.house_for_years(fitting[0], obs.years), confidence, method)
        reason = "multiple_window_matches" if fitting else "name_match_outside_window"
        return PersonResolution(None, None, None, method, tuple(fitting or sorted(found)), reason)
    return PersonResolution(None, None, None, "siop_name_window", (), "no_name_match")


# The mandate of an amendment (ADR-021 §2) is derived in the database, once: SQL function
# mandate_for_amendment(person_id, house, year) and view amendment_mandate (migration 012).

UNKNOWN_AUTHOR_CODE = "S/I"


def prune_orphan_authors(conn: Connection, *, code_pattern: str | None = None) -> int:
    """Delete authors no amendment references any more (codes that left the loaded years/types);
    the seeded unknown author 'S/I' is always kept. person_identity(siop) links and review rows are
    keyed by code and survive, so a code that comes back resolves the same way. code_pattern (SQL
    LIKE on siop_code) scopes the prune for tests. Idempotent."""
    return conn.execute(text(
        "DELETE FROM author au WHERE au.siop_code IS DISTINCT FROM :unknown "
        "AND (CAST(:pattern AS text) IS NULL OR au.siop_code LIKE :pattern) "
        "AND NOT EXISTS (SELECT 1 FROM amendment a WHERE a.author_id = au.id)"
    ), {"unknown": UNKNOWN_AUTHOR_CODE, "pattern": code_pattern}).rowcount


@dataclass
class AuthorLoadResult:
    codes: int = 0
    by_kind: Counter = field(default_factory=Counter)
    linked: Counter = field(default_factory=Counter)
    reviews_opened: int = 0
    reviews_auto_resolved: int = 0
    bancada_without_uf: int = 0
    suspect_collective_names: int = 0

    def as_stats(self) -> dict[str, int]:
        return {
            "codes": self.codes, "reviews_opened": self.reviews_opened,
            "reviews_auto_resolved": self.reviews_auto_resolved, "bancada_without_uf": self.bancada_without_uf,
            "suspect_collective_names": self.suspect_collective_names,
            **{f"kind_{k}": n for k, n in self.by_kind.items()},
            **{f"linked_{m}": n for m, n in self.linked.items()},
        }


def upsert_authors(conn: Connection, observations: Mapping[str, AuthorObservation],
                   rules: AuthorCodeRules = DEFAULT_RULES,
                   index: PersonNameIndex | None = None) -> tuple[dict[str, int], AuthorLoadResult]:
    """One author per code (upsert on siop_code); returns ({siop_code: author_id}, result)."""
    result = AuthorLoadResult(codes=len(observations))
    index = index or PersonNameIndex.from_db(conn)
    codes = sorted(observations)
    linked = dict(conn.execute(text(
        "SELECT source_id, person_id FROM person_identity WHERE source = 'siop' AND source_id = ANY(:codes)"
    ), {"codes": codes}).all())
    rows = []
    for code in codes:
        obs = observations[code]
        kind = classify_author_code(code, rules)
        spec = {"siop_code": code, "display_name": obs.display_name(), "uf": None, "person_id": None, "house": None}
        if kind == "invalid":
            raise ValueError(f"author code {code!r} is neither an integer nor a known placeholder")
        if kind != "unknown" and (kind == "person") == looks_collective(spec["display_name"]):
            result.suspect_collective_names += 1
            log.warning("author code %s (%s) has the name %r", code, kind, spec["display_name"])
        if kind == "unknown":
            spec["display_name"] = UNKNOWN_AUTHOR_NAME
        elif kind == "bancada":
            spec["uf"] = bancada_uf(spec["display_name"])
            result.bancada_without_uf += spec["uf"] is None
        elif kind == "person":
            resolution = resolve_person_code(obs, index, linked.get(code))
            if resolution.person_id is not None:
                kind = "deputy" if resolution.house == "camara" else "senator"
                spec.update(person_id=resolution.person_id, house=resolution.house)
                result.linked[resolution.method] += 1
                if code not in linked:
                    conn.execute(text(
                        "INSERT INTO person_identity (person_id, source, source_id, confidence, method) "
                        "VALUES (:p, 'siop', :c, :conf, :m) ON CONFLICT (source, source_id) DO NOTHING"
                    ), {"p": resolution.person_id, "c": code, "conf": resolution.confidence, "m": resolution.method})
                result.reviews_auto_resolved += conn.execute(text(
                    "UPDATE identity_review SET status = 'resolved', resolved_at = now(), note = :n "
                    "WHERE source = 'siop' AND source_id = :c AND status = 'open'"
                ), {"c": code, "n": f"auto: {resolution.method}"}).rowcount
            else:
                kind = "person_unresolved"
                result.reviews_opened += conn.execute(text(
                    "INSERT INTO identity_review (source, source_id, candidate_person_ids, reason, note) "
                    "VALUES ('siop', :c, :cands, :r, :n) "
                    "ON CONFLICT (source, source_id) WHERE status = 'open' DO NOTHING"
                ), {"c": code, "cands": list(resolution.candidates), "r": resolution.review_reason,
                    "n": f"SIOP names: {'; '.join(obs.names())[:500]}"}).rowcount
        spec["kind"] = kind
        result.by_kind[kind] += 1
        rows.append(spec)
    if rows:
        stmt = pg_insert(author)
        conn.execute(stmt.on_conflict_do_update(constraint="uq_author_siop_code", set_={
            c: stmt.excluded[c] for c in ("kind", "display_name", "uf", "person_id", "house")}), rows)
    ids = dict(conn.execute(text("SELECT siop_code, id FROM author WHERE siop_code = ANY(:codes)"),
                            {"codes": codes}).all())
    return ids, result


def write_authors(engine: Engine, observations: Mapping[str, AuthorObservation], *, partition_key: str,
                  rules: AuthorCodeRules = DEFAULT_RULES, profile: str = "full"
                  ) -> tuple[dict[str, int], PartitionResult]:
    """upsert_authors in one transaction, reconciled (one author per code) and logged as 'siop_authors'."""
    ids: dict[str, int] = {}
    try:
        with engine.begin() as conn:
            ids, loaded = upsert_authors(conn, observations, rules)
            if len(ids) != len(observations):
                raise ReconciliationError(f"{len(ids)} authors persisted for {len(observations)} codes")
        result = PartitionResult("siop_authors", partition_key, "ok", len(observations), len(ids), None, None,
                                 loaded.as_stats())
    except Exception as exc:  # noqa: BLE001 - logged as an 'error' run, previous state kept
        log.exception("author load failed")
        ids = {}
        result = PartitionResult("siop_authors", partition_key, "error", len(observations), 0, None, None, {},
                                 f"{type(exc).__name__}: {exc}"[:2000])
    log_partition(engine, result, profile=profile)
    return ids, result
