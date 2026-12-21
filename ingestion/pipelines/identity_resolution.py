"""Person identity resolution across Câmara and Senado (ADR-018). SIOP authors: siop_authors.py.

Rules, in order: (a) same CPF hash (Câmara records); (b) exact normalised civil name + birth
date (confidence 'exact'); (c) civil-name token subset (>= 2 tokens) + birth date
('token'); otherwise a new person. More than one candidate at any step -> a new person
plus an open identity_review row; nothing is merged under ambiguity. A record that
already has a person_identity row keeps it (manual links are never overwritten).
"""
from __future__ import annotations

import logging
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Sequence

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from pipelines.normalize import normalize_civil_name, tokens_match
from pipelines.partition_load import PartitionResult, ReconciliationError, log_partition
from pipelines.v2_schema import mandate

log = logging.getLogger("identity_resolution")

LEGISLATURE_PERIODS: dict[int, tuple[date, date]] = {
    52: (date(2003, 2, 1), date(2007, 1, 31)),
    53: (date(2007, 2, 1), date(2011, 1, 31)),
    54: (date(2011, 2, 1), date(2015, 1, 31)),
    55: (date(2015, 2, 1), date(2019, 1, 31)),
    56: (date(2019, 2, 1), date(2023, 1, 31)),
    57: (date(2023, 2, 1), date(2027, 1, 31)),
}
DEFAULT_LEGISLATURES = tuple(sorted(LEGISLATURE_PERIODS))


class MissingMandateError(Exception):
    """A quota row names a parliamentarian with no mandate; run the identity loaders first."""


def legislature_for_start_year(year: int | None) -> int | None:
    for legislature, (start, _end) in LEGISLATURE_PERIODS.items():
        if start.year == year:
            return legislature
    return None


@dataclass(frozen=True)
class MandateIn:
    house: str
    house_member_id: str
    legislature: int
    start_date: date | None
    end_date: date | None
    party: str | None
    uf: str | None
    source_mandate_id: str | None = None
    display_name: str | None = None   # parliamentary name in this house/legislature (ADR-021)


@dataclass(frozen=True)
class SourcePerson:
    source: str
    source_id: str
    civil_name: str
    display_name: str
    birth_date: date | None
    cpf_hash: str | None
    mandates: tuple[MandateIn, ...] = ()
    photo_url: str | None = None   # the house's official photo URL (hotlinked, never downloaded; ADR-025)
    cpf_mask_hash: str | None = None  # keyed HMAC of visible 6 middle CPF digits + civil name (ADR-032)


@dataclass
class KnownPerson:
    id: int
    civil_name_norm: str
    birth_date: date | None
    cpf_hash: str | None
    cpf_mask_hash: str | None = None


@dataclass(frozen=True)
class Resolution:
    person_id: int | None
    confidence: str | None
    method: str
    candidates: tuple[int, ...] = ()
    review_reason: str | None = None


def _review(people: list[KnownPerson], reason: str) -> Resolution:
    return Resolution(None, None, "source_record", tuple(sorted(p.id for p in people)), reason)


class PersonIndex:
    def __init__(self, people: Iterable[KnownPerson] = ()):
        self._by_id: dict[int, KnownPerson] = {}
        self._by_cpf_hash: dict[str, KnownPerson] = {}
        self._by_name: dict[str, list[KnownPerson]] = defaultdict(list)
        self._by_birth: dict[date, list[KnownPerson]] = defaultdict(list)
        for person in people:
            self.add(person)

    def add(self, person: KnownPerson) -> None:
        self._by_id[person.id] = person
        if person.cpf_hash:
            self._by_cpf_hash[person.cpf_hash] = person
        self._by_name[person.civil_name_norm].append(person)
        if person.birth_date is not None:
            self._by_birth[person.birth_date].append(person)

    def fill_gaps(self, person_id: int, *, cpf_hash: str | None, birth_date: date | None,
                  cpf_mask_hash: str | None = None) -> None:
        person = self._by_id[person_id]
        if cpf_hash and not person.cpf_hash:
            person.cpf_hash = cpf_hash
            self._by_cpf_hash[cpf_hash] = person
        if birth_date is not None and person.birth_date is None:
            person.birth_date = birth_date
            self._by_birth[birth_date].append(person)
        if cpf_mask_hash is not None:
            person.cpf_mask_hash = cpf_mask_hash

    def resolve(self, sp: SourcePerson) -> Resolution:
        if sp.cpf_hash and sp.cpf_hash in self._by_cpf_hash:
            return Resolution(self._by_cpf_hash[sp.cpf_hash].id, "exact", "cpf")
        norm = normalize_civil_name(sp.civil_name)

        def eligible(p: KnownPerson) -> bool:  # two different CPFs are two different humans
            return not (sp.cpf_hash and p.cpf_hash and p.cpf_hash != sp.cpf_hash)

        if sp.birth_date is not None:
            exact = [p for p in self._by_name.get(norm, ()) if p.birth_date == sp.birth_date and eligible(p)]
            if len(exact) == 1:
                return Resolution(exact[0].id, "exact", "civil_name_birth")
            if exact:
                return _review(exact, "multiple_exact_matches")
            token = [p for p in self._by_birth.get(sp.birth_date, ())
                     if eligible(p) and tokens_match(norm, p.civil_name_norm)]
            if len(token) == 1:
                return Resolution(token[0].id, "token", "civil_name_tokens_birth")
            if token:
                return _review(token, "multiple_token_matches")
            return Resolution(None, None, "source_record")
        same_name = [p for p in self._by_name.get(norm, ()) if eligible(p)]
        if same_name:
            return _review(same_name, "name_match_without_birth_date")
        return Resolution(None, None, "source_record")


@dataclass
class IdentityLoadResult:
    records: int = 0
    existing: int = 0
    persons_created: int = 0
    reviews_opened: int = 0
    mandates: int = 0
    linked: Counter = field(default_factory=Counter)

    def as_stats(self) -> dict[str, int]:
        return {
            "records": self.records, "existing": self.existing, "persons_created": self.persons_created,
            "reviews_opened": self.reviews_opened, "mandates": self.mandates,
            **{f"linked_{method}": n for method, n in self.linked.items()},
        }


def _create_person(conn: Connection, index: PersonIndex, sp: SourcePerson) -> int:
    norm = normalize_civil_name(sp.civil_name)
    person_id = conn.execute(text(
        "INSERT INTO person (civil_name, civil_name_norm, display_name, birth_date, cpf_hash, cpf_mask_hash) "
        "VALUES (:civil, :norm, :display, :birth, :cpf, :cpf_mask) RETURNING id"
    ), {"civil": sp.civil_name.strip(), "norm": norm, "display": (sp.display_name or sp.civil_name).strip(),
        "birth": sp.birth_date, "cpf": sp.cpf_hash, "cpf_mask": sp.cpf_mask_hash}).scalar_one()
    index.add(KnownPerson(person_id, norm, sp.birth_date, sp.cpf_hash, sp.cpf_mask_hash))
    return person_id


def _link(conn: Connection, person_id: int, sp: SourcePerson, confidence: str, method: str) -> None:
    conn.execute(text(
        "INSERT INTO person_identity (person_id, source, source_id, confidence, method) "
        "VALUES (:p, :s, :i, :c, :m) ON CONFLICT (source, source_id) DO NOTHING"
    ), {"p": person_id, "s": sp.source, "i": sp.source_id, "c": confidence, "m": method})


def _set_photo(conn: Connection, sp: SourcePerson) -> None:
    """The source's current photo URL on its identity row (also for identities that already exist:
    the link to the person never moves, the photo follows the source; a source that drops the photo clears it)."""
    conn.execute(text(
        "UPDATE person_identity SET photo_url = :url WHERE source = :s AND source_id = :i "
        "AND photo_url IS DISTINCT FROM :url"
    ), {"url": sp.photo_url, "s": sp.source, "i": sp.source_id})


def _fill_person_gaps(conn: Connection, index: PersonIndex, person_id: int, sp: SourcePerson) -> None:
    person = index._by_id[person_id]
    cpf_conflict = bool(
        sp.cpf_hash and sp.cpf_hash in index._by_cpf_hash and index._by_cpf_hash[sp.cpf_hash].id != person_id
    )
    set_cpf = sp.cpf_hash if sp.cpf_hash and not person.cpf_hash and not cpf_conflict else None
    set_birth = sp.birth_date if sp.birth_date and not person.birth_date else None
    # Keyed cpf_mask_hash (ADR-032) overwrites on backfill or key rotation, but a NULL source
    # (e.g. Senado or a run without CPF_MASK_HMAC_KEY) never clears an existing digest.
    set_mask = (
        sp.cpf_mask_hash
        if sp.cpf_mask_hash and not cpf_conflict and sp.cpf_mask_hash != person.cpf_mask_hash
        else None
    )
    if not set_cpf and not set_birth and not set_mask:
        return
    conn.execute(text(
        "UPDATE person SET cpf_hash = COALESCE(cpf_hash, :cpf), birth_date = COALESCE(birth_date, :birth), "
        "cpf_mask_hash = COALESCE(:cpf_mask, cpf_mask_hash), updated_at = now() WHERE id = :id"
    ), {"id": person_id, "cpf": set_cpf, "birth": set_birth, "cpf_mask": set_mask})
    index.fill_gaps(person_id, cpf_hash=set_cpf, birth_date=set_birth, cpf_mask_hash=set_mask)


def _open_review(conn: Connection, sp: SourcePerson, resolution: Resolution) -> int:
    return conn.execute(text(
        "INSERT INTO identity_review (source, source_id, candidate_person_ids, reason) "
        "VALUES (:s, :i, :c, :r) ON CONFLICT (source, source_id) WHERE status = 'open' DO NOTHING"
    ), {"s": sp.source, "i": sp.source_id, "c": list(resolution.candidates), "r": resolution.review_reason}).rowcount


def _upsert_mandates(conn: Connection, person_id: int, mandates: Sequence[MandateIn]) -> int:
    unique = {(m.house, m.house_member_id, m.legislature): m for m in mandates}
    if not unique:
        return 0
    rows = [{
        "person_id": person_id, "house": m.house, "house_member_id": m.house_member_id,
        "legislature": m.legislature, "start_date": m.start_date, "end_date": m.end_date,
        "party": m.party, "uf": m.uf, "source_mandate_id": m.source_mandate_id, "display_name": m.display_name,
    } for m in unique.values()]
    stmt = pg_insert(mandate)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_mandate_house_member_leg",
        set_={c: stmt.excluded[c] for c in (
            "person_id", "start_date", "end_date", "party", "uf", "source_mandate_id", "display_name")},
    )
    conn.execute(stmt, rows)
    return len(rows)


def upsert_people(conn: Connection, people: Sequence[SourcePerson]) -> IdentityLoadResult:
    result = IdentityLoadResult(records=len(people))
    index = PersonIndex(KnownPerson(*row) for row in conn.execute(
        text("SELECT id, civil_name_norm, birth_date, cpf_hash, cpf_mask_hash FROM person")))
    known = {(s, sid): pid for s, sid, pid in conn.execute(
        text("SELECT source, source_id, person_id FROM person_identity"))}
    for sp in people:
        if not normalize_civil_name(sp.civil_name):
            raise ValueError(f"{sp.source} {sp.source_id}: empty civil name")
        person_id = known.get((sp.source, sp.source_id))
        if person_id is not None:
            result.existing += 1
        else:
            resolution = index.resolve(sp)
            if resolution.person_id is not None:
                person_id = resolution.person_id
                _link(conn, person_id, sp, resolution.confidence, resolution.method)
                result.linked[resolution.method] += 1
            else:
                person_id = _create_person(conn, index, sp)
                _link(conn, person_id, sp, "exact", "source_record")
                result.persons_created += 1
                if resolution.review_reason:
                    result.reviews_opened += _open_review(conn, sp, resolution)
            known[(sp.source, sp.source_id)] = person_id
        _fill_person_gaps(conn, index, person_id, sp)
        _set_photo(conn, sp)
        result.mandates += _upsert_mandates(conn, person_id, sp.mandates)
    return result


def write_identity(engine: Engine, source_label: str, partition_key: str, people: Sequence[SourcePerson],
                   *, extra_stats: dict | None = None) -> PartitionResult:
    """Upsert one source's people in one transaction, reconcile identities, log the run."""
    ids = [p.source_id for p in people]
    sources = {p.source for p in people}
    try:
        if len(set(ids)) != len(ids) or len(sources) > 1:
            raise ReconciliationError("identity records must be unique and come from one source")
        with engine.begin() as conn:
            loaded = upsert_people(conn, people)
            persisted = conn.execute(text(
                "SELECT count(*) FROM person_identity WHERE source = :s AND source_id = ANY(:ids)"
            ), {"s": next(iter(sources), ""), "ids": ids}).scalar_one()
            if persisted != len(people):
                raise ReconciliationError(f"{persisted} identities persisted for {len(people)} records")
        result = PartitionResult(source_label, partition_key, "ok", len(people), persisted, None, None,
                                 {**loaded.as_stats(), **(extra_stats or {})})
    except Exception as exc:  # noqa: BLE001 - logged as an 'error' run, previous state kept
        log.exception("identity load %s failed", source_label)
        result = PartitionResult(source_label, partition_key, "error", len(people), 0, None, None,
                                 dict(extra_stats or {}), f"{type(exc).__name__}: {exc}"[:2000])
    log_partition(engine, result)
    return result


def pick_mandate(options: list[tuple[int, date | None, date | None]], when: date) -> tuple[int, bool]:
    covering = [o for o in options if (o[1] is None or o[1] <= when) and (o[2] is None or when <= o[2])]
    if covering:
        return max(covering, key=lambda o: o[1] or date.min)[0], True

    def distance(option: tuple[int, date | None, date | None]) -> int:
        _id, start, end = option
        if start is not None and when < start:
            return (start - when).days
        if end is not None and when > end:
            return (when - end).days
        return 0

    return min(options, key=distance)[0], False
