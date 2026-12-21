"""CGU amendments v2: EmendasParlamentares.zip -> author, amendment, amendment_payment (ADR-019, ADR-021).

One run loads one CGU snapshot for the payment years asked (default 2020-2026) and the amendment
types of the active data profile (profiles.yaml, DATA_PROFILE / --profile):
1. scan the PorFavorecido CSV once: author observations, amendment specs, source totals;
2. authors (siop_authors.write_authors), then amendments (one transaction, upsert by code,
   attributes from EmendasParlamentares.csv) - both logged in dataset_partition;
3. one replace_partition per payment year (source 'cgu_amendments', key '<year>'): the predicate
   covers every type of that year, so a profile switch replaces the year cleanly; rows and sums
   are reconciled in total and per type;
4. prune amendments left without payments (and their convênios, which reference them);
5. convênios (ADR-023): when every payment year was ok, one replace_partition of
   EmendasParlamentares_Convenios.csv (source 'cgu_convenios', key '<snapshot>') for the amendments
   held; the convenente is linked to a supplier only by name among the same amendment's payees;
   then delete the downloaded ZIP when every step was ok (it holds masked CPFs and names of
   individuals).
The whole run holds the advisory lock 'cgu_amendments'.
Run: python -m pipelines.cgu_amendments_loader [--years 2020 ... 2026] [--profile full] [--zip PATH] [--keep-zip]
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Sequence

from sqlalchemy import and_, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from pipelines.cgu_amendments_reader import (
    CGU_ZIP_URL, CONVENIOS_CSV, PAYMENTS_CSV, AmendmentAttributes, CguFormatError, ConvenioRow, PaymentRow,
    iter_convenio_rows, iter_payment_rows, read_amendment_attributes,
)
from pipelines.http_cache import DEFAULT_CACHE_DIR, download
from pipelines.normalize import RowHasher
from pipelines.partition_load import (
    Partition, PartitionResult, ReconciliationError, StagedPartition, advisory_lock, log_partition, replace_partition,
)
from pipelines.profiles import DataProfile, get_profile
from pipelines.siop_authors import (
    DEFAULT_RULES, AuthorCodeRules, AuthorObservation, PersonNameIndex, parse_author_name, write_authors,
)
from pipelines.supplier_dim import assign_beneficiary_ids, classify_beneficiary, match_convenente
from pipelines.v2_read_model import refresh_after_load
from pipelines.v2_schema import amendment, amendment_convenio, amendment_payment, make_engine

log = logging.getLogger("cgu_amendments_loader")
SOURCE = "cgu_amendments"
LOCK_NAME = "cgu_amendments"
DEFAULT_YEARS = tuple(range(2020, 2027))
CONVENIOS_SOURCE = "cgu_convenios"
SNAPSHOT_KEY = "EmendasParlamentares.zip"


def synthetic_code(amendment_type: str, author_code: str, number: str | None, year: int) -> str:
    """'SI-<hash8>' for emendas the CGU lists as 'Sem informação' (spec: never collide - checked)."""
    digest = hashlib.sha256(f"{amendment_type}|{author_code}|{number or ''}|{year}".encode("utf-8")).hexdigest()
    return f"SI-{digest[:8]}"


def amendment_key(row: PaymentRow) -> tuple[str, bool]:
    if row.amendment_code:
        return row.amendment_code, False
    return synthetic_code(row.type, row.author_code, row.number, row.payment_month.year), True


@dataclass
class AmendmentSpec:
    code: str
    synthetic: bool
    author_code: str
    year: int
    number: str | None
    type_money: Counter = field(default_factory=Counter)   # type -> sum of |value|
    type_rows: Counter = field(default_factory=Counter)

    def dominant_type(self) -> str:
        """The type with most money (then rows, then name): 56 CGU codes carry two types."""
        return max(self.type_rows, key=lambda t: (self.type_money[t], self.type_rows[t], t))


@dataclass
class ScanResult:
    authors: dict[str, AuthorObservation] = field(default_factory=dict)
    amendments: dict[str, AmendmentSpec] = field(default_factory=dict)
    source_rows: Counter = field(default_factory=Counter)        # (year, type) -> rows, every type
    source_sums: dict = field(default_factory=lambda: defaultdict(Decimal))
    years_present: set[int] = field(default_factory=set)

    def totals_for(self, year: int) -> dict[str, tuple[int, Decimal]]:
        return {t: (n, self.source_sums[(y, t)]) for (y, t), n in self.source_rows.items() if y == year}


def scan_payments(rows: Iterable[PaymentRow], *, profile: DataProfile) -> ScanResult:
    """Pass 1: authors and amendments of the rows the profile loads; source totals for every type."""
    scan = ScanResult()
    synthetic_keys: dict[str, tuple] = {}
    for row in rows:
        year = row.payment_month.year
        scan.years_present.add(year)
        scan.source_rows[(year, row.type)] += 1
        scan.source_sums[(year, row.type)] += row.value
        if not profile.loads(row.type):
            continue
        scan.authors.setdefault(row.author_code, AuthorObservation(row.author_code)).observe(
            row.author_name, row.amendment_year, row.payment_month)
        code, synthetic = amendment_key(row)
        if synthetic:
            key = (row.type, row.author_code, row.number, year)
            if synthetic_keys.setdefault(code, key) != key:
                raise CguFormatError(f"synthetic code collision on {code}: {synthetic_keys[code]} vs {key}")
        spec = scan.amendments.get(code)
        if spec is None:
            spec = scan.amendments[code] = AmendmentSpec(code, synthetic, row.author_code, row.amendment_year, row.number)
        elif spec.author_code != row.author_code:
            raise CguFormatError(f"emenda {code} has two author codes: {spec.author_code}, {row.author_code}")
        spec.type_money[row.type] += abs(row.value)
        spec.type_rows[row.type] += 1
    return scan


def upsert_amendments(conn: Connection, specs: dict[str, AmendmentSpec], author_ids: dict[str, int],
                      attributes: dict[str, AmendmentAttributes]) -> dict[str, int]:
    rows = []
    for code, spec in sorted(specs.items()):
        attrs = attributes.get(code)
        rows.append({
            "code": code, "synthetic_code": spec.synthetic, "type": spec.dominant_type(),
            "author_id": author_ids[spec.author_code], "year": spec.year, "number": spec.number,
            "function": attrs.function if attrs else None, "subfunction": attrs.subfunction if attrs else None,
            "locality": attrs.locality if attrs else None,
        })
    for start in range(0, len(rows), 5000):
        stmt = pg_insert(amendment)
        conn.execute(stmt.on_conflict_do_update(constraint="uq_amendment_code", set_={
            **{c: stmt.excluded[c] for c in ("synthetic_code", "type", "author_id", "year", "number",
                                             "function", "subfunction", "locality")},
            "updated_at": func.now()}), rows[start:start + 5000])
    return dict(conn.execute(select(amendment.c.code, amendment.c.id).where(amendment.c.code.in_(list(specs)))).all())


def write_amendments(engine: Engine, specs: dict[str, AmendmentSpec], author_ids: dict[str, int],
                     attributes: dict[str, AmendmentAttributes], *, partition_key: str, profile: str = "full"
                     ) -> PartitionResult:
    stats = {
        "synthetic_codes": sum(s.synthetic for s in specs.values()),
        "multi_type_codes": sum(len(s.type_rows) > 1 for s in specs.values()),
        "codes_without_attributes": sum(1 for c, s in specs.items() if not s.synthetic and c not in attributes),
        "codes_with_several_attribute_rows": sum(1 for c in specs if c in attributes and attributes[c].source_rows > 1),
    }
    try:
        with engine.begin() as conn:
            ids = upsert_amendments(conn, specs, author_ids, attributes)
            if len(ids) != len(specs):
                raise ReconciliationError(f"{len(ids)} amendments persisted for {len(specs)} codes")
        result = PartitionResult("cgu_amendment_dim", partition_key, "ok", len(specs), len(ids), None, None, stats)
    except Exception as exc:  # noqa: BLE001 - logged as an 'error' run, previous state kept
        log.exception("amendment dimension load failed")
        result = PartitionResult("cgu_amendment_dim", partition_key, "error", len(specs), 0, None, None, stats,
                                 f"{type(exc).__name__}: {exc}"[:2000])
    log_partition(engine, result, profile=profile)
    return result


def payment_partition(year: int, source_file: str, partition_key: str) -> Partition:
    return Partition(SOURCE, partition_key, amendment_payment, and_(
        amendment_payment.c.source_file == source_file,
        amendment_payment.c.payment_month >= date(year, 1, 1),
        amendment_payment.c.payment_month < date(year + 1, 1, 1),
    ), value_column="value_brl")


def stage_payment_year(conn: Connection, rows: Iterable[PaymentRow], *, year: int, profile: DataProfile,
                       source_file: str, author_ids: dict[str, int], index: PersonNameIndex,
                       source_totals: dict[str, tuple[int, Decimal]] | None = None) -> StagedPartition:
    """Stage one payment year. source_totals (type -> rows, sum over every type, from the scan pass)
    are recorded in the stats and must equal the staged rows of every loaded type."""
    hasher = RowHasher(source_file)
    stats: Counter = Counter()
    by_type: dict[str, list] = defaultdict(lambda: [0, Decimal("0")])
    staged: list[dict] = []
    for row in rows:
        if row.payment_month.year != year:
            continue
        if not profile.loads(row.type):
            stats["skipped_profile_rows"] += 1
            continue
        code, synthetic = amendment_key(row)
        name = parse_author_name(row.author_name)
        indicated_by = index.person_in_force(name.successor, row.payment_month) if name.successor else None
        beneficiary = classify_beneficiary(row.beneficiary_code, row.beneficiary_name, row.legal_nature,
                                           row.beneficiary_type, row.uf, row.municipality)
        stats[f"beneficiary_{beneficiary.kind}"] += 1
        stats["negative_rows"] += row.value < 0
        stats["zero_rows"] += row.value == 0
        stats["synthetic_code_rows"] += synthetic
        stats["successor_rows"] += name.successor is not None
        stats["successor_unresolved"] += name.successor is not None and indicated_by is None
        by_type[row.type][0] += 1
        by_type[row.type][1] += row.value
        staged.append({
            "_code": code, "_beneficiary": beneficiary, "_author_id": author_ids[row.author_code],
            "type": row.type, "payment_month": row.payment_month,
            "beneficiary_masked": beneficiary.masked, "beneficiary_type": row.beneficiary_type,
            "uf": row.uf, "municipality": row.municipality, "value_brl": row.value,
            "indicated_by_name": name.successor, "indicated_by_person_id": indicated_by,
            "source_file": source_file, "source_row_hash": hasher(row.line_key),
        })
    codes = sorted({r["_code"] for r in staged})
    ids = dict(conn.execute(select(amendment.c.code, amendment.c.id).where(amendment.c.code.in_(codes))).all())
    missing = [c for c in codes if c not in ids]
    if missing:
        raise ReconciliationError(f"{len(missing)} emenda codes have no amendment row: {missing[:10]}")
    for r in staged:
        r["amendment_id"] = ids[r.pop("_code")]
    assign_beneficiary_ids(conn, staged)
    stats["duplicate_rows"] = hasher.duplicates
    stats["masked_beneficiary_rows"] = sum(r["beneficiary_masked"] for r in staged)
    for slug, (n, total) in by_type.items():
        stats[f"rows_{slug}"] = n
        stats[f"sum_{slug}"] = str(total)
    if source_totals is not None:
        for slug, (n, total) in sorted(source_totals.items()):
            stats[f"source_rows_{slug}"] = n
            stats[f"source_sum_{slug}"] = str(total)
            if profile.loads(slug) and (by_type.get(slug, [0, Decimal("0")]) != [n, total]):
                raise ReconciliationError(f"{slug} {year}: staged {by_type.get(slug)} but the scan saw {(n, total)}")
    total = sum((r["value_brl"] for r in staged), Decimal("0"))
    return StagedPartition(staged, len(staged), total, dict(stats))


def reconcile_types(conn: Connection, partition: Partition, staged: StagedPartition) -> None:
    expected = {k[5:]: (v, Decimal(staged.stats[f"sum_{k[5:]}"])) for k, v in staged.stats.items() if k.startswith("rows_")}
    persisted = {t: (n, s) for t, n, s in conn.execute(
        select(amendment_payment.c.type, func.count(), func.sum(amendment_payment.c.value_brl))
        .where(partition.predicate).group_by(amendment_payment.c.type))}
    if persisted != expected:
        raise ReconciliationError(f"per-type mismatch: source {expected} persisted {persisted}")


def load_payment_year(engine: Engine, zip_path: Path, *, year: int, profile: DataProfile, author_ids: dict[str, int],
                      index: PersonNameIndex, source_file: str = PAYMENTS_CSV, partition_key: str | None = None,
                      source_totals: dict[str, tuple[int, Decimal]] | None = None,
                      allow_empty: bool = False) -> PartitionResult:
    partition = payment_partition(year, source_file, partition_key or str(year))
    holder: dict[str, StagedPartition] = {}

    def stage(conn: Connection) -> StagedPartition:
        holder["staged"] = stage_payment_year(conn, iter_payment_rows(zip_path, years={year}), year=year,
                                              profile=profile, source_file=source_file,
                                              author_ids=author_ids, index=index, source_totals=source_totals)
        return holder["staged"]

    return replace_partition(engine, partition, stage, profile=profile.name, allow_empty=allow_empty,
                             after_insert=lambda conn: reconcile_types(conn, partition, holder["staged"]))


def prune_orphan_amendments(engine: Engine, *, year: int | None = None) -> int:
    """Delete amendments with no payment left (e.g. types dropped by a profile switch), together
    with their convênio rows (the convênio step of the same run reloads the ones that still apply)."""
    orphan = ("(CAST(:y AS integer) IS NULL OR a.year = :y) "
              "AND NOT EXISTS (SELECT 1 FROM amendment_payment p WHERE p.amendment_id = a.id)")
    with engine.begin() as conn:
        conn.execute(text(f"DELETE FROM amendment_convenio c USING amendment a WHERE c.amendment_id = a.id AND {orphan}"),
                     {"y": year})
        return conn.execute(text(f"DELETE FROM amendment a WHERE {orphan}"), {"y": year}).rowcount


def convenio_partition(source_file: str, partition_key: str) -> Partition:
    return Partition(CONVENIOS_SOURCE, partition_key, amendment_convenio,
                     amendment_convenio.c.source_file == source_file, value_column="value_brl")


def convenente_candidates(conn: Connection, amendment_ids: Sequence[int]) -> dict[int, list[tuple[int, str, list[str]]]]:
    """Per amendment id, the (supplier id, canonical name, aliases) of its company / public-entity payees."""
    out: dict[int, list[tuple[int, str, list[str]]]] = defaultdict(list)
    for start in range(0, len(amendment_ids), 5000):
        for amendment_id, supplier_id, name, aliases in conn.execute(text(
                "SELECT DISTINCT p.amendment_id, s.id, s.canonical_name, s.aliases FROM amendment_payment p "
                "JOIN supplier s ON s.id = p.beneficiary_supplier_id "
                "WHERE s.kind IN ('company', 'public_entity') AND p.amendment_id = ANY(:ids)"),
                {"ids": list(amendment_ids[start:start + 5000])}):
            out[amendment_id].append((supplier_id, name, list(aliases or [])))
    return out


def stage_convenios(conn: Connection, rows: Iterable[ConvenioRow], *, source_file: str) -> StagedPartition:
    """Rows whose emenda code has an amendment row, in file order. Skips: no code ('Sem informação')
    and codes the database does not hold (pre-window emendas, types the profile does not load)."""
    hasher = RowHasher(source_file)
    stats: Counter = Counter({k: 0 for k in ("file_rows", "skipped_no_code", "skipped_no_amendment",
                                             "convenente_matched", "non_numeric_convenio")})
    coded: list[ConvenioRow] = []
    for row in rows:
        stats["file_rows"] += 1
        if row.amendment_code is None:
            stats["skipped_no_code"] += 1
        else:
            coded.append(row)
    codes = sorted({r.amendment_code for r in coded})
    ids: dict[str, int] = {}
    for start in range(0, len(codes), 5000):
        ids.update(conn.execute(select(amendment.c.code, amendment.c.id).where(
            amendment.c.code.in_(codes[start:start + 5000]))).all())
    candidates = convenente_candidates(conn, sorted(ids.values()))
    staged: list[dict] = []
    codes_per_number: dict[str, set[str]] = defaultdict(set)
    for row in coded:
        amendment_id = ids.get(row.amendment_code)
        if amendment_id is None:
            stats["skipped_no_amendment"] += 1
            continue
        supplier_id = match_convenente(candidates.get(amendment_id, ()), row.convenente_name)
        stats["convenente_matched"] += supplier_id is not None
        stats["non_numeric_convenio"] += not row.convenio_number.isdigit()
        codes_per_number[row.convenio_number].add(row.amendment_code)
        staged.append({
            "amendment_id": amendment_id, "convenio_number": row.convenio_number, "type": row.type,
            "convenente_name": row.convenente_name, "convenente_supplier_id": supplier_id,
            "object_description": row.object_description, "function": row.function,
            "subfunction": row.subfunction, "locality": row.locality, "published_date": row.published_date,
            "value_brl": row.value, "source_file": source_file, "source_row_hash": hasher(row.line_key),
        })
    stats["shared_convenios"] = sum(len(c) > 1 for c in codes_per_number.values())
    stats["duplicate_rows"] = hasher.duplicates
    total = sum((r["value_brl"] for r in staged), Decimal("0"))
    return StagedPartition(staged, len(staged), total, dict(stats))


def load_convenios(engine: Engine, zip_path: Path, *, profile: DataProfile, source_file: str = CONVENIOS_CSV,
                   partition_key: str = SNAPSHOT_KEY) -> PartitionResult:
    """Step 5: replace the convênio partition of this snapshot (rows and sum of the kept rows are
    reconciled). allow_empty: the Pix profile holds no amendment that has a convênio."""
    return replace_partition(
        engine, convenio_partition(source_file, partition_key),
        lambda conn: stage_convenios(conn, iter_convenio_rows(zip_path), source_file=source_file),
        profile=profile.name, allow_empty=True)


@dataclass
class CguLoadResult:
    authors: PartitionResult | None = None
    amendments: PartitionResult | None = None
    payments: list[PartitionResult] = field(default_factory=list)
    pruned_amendments: int = 0
    convenios: PartitionResult | None = None

    @property
    def ok(self) -> bool:
        steps = [self.authors, self.amendments, *self.payments, self.convenios]
        return all(s is not None and s.ok for s in steps) and bool(self.payments)


def load_cgu_amendments(engine: Engine, zip_path: Path, *, years: Sequence[int], profile: DataProfile,
                        source_file: str = PAYMENTS_CSV, convenios_file: str = CONVENIOS_CSV, key_prefix: str = "",
                        rules: AuthorCodeRules = DEFAULT_RULES, prune_year: int | None = None) -> CguLoadResult:
    """Steps 1-5 of the module docstring. key_prefix / source_file / convenios_file / rules / prune_year exist so tests
    can run on sentinel data ('TEST-' keys, sentinel code ranges, amendments of year 2099)."""
    out = CguLoadResult()
    wanted = set(years)
    scan = scan_payments(iter_payment_rows(zip_path, years=wanted), profile=profile)
    author_ids, out.authors = write_authors(engine, scan.authors, partition_key=f"{key_prefix}{SNAPSHOT_KEY}",
                                            rules=rules, profile=profile.name)
    if not out.authors.ok:
        return out
    out.amendments = write_amendments(engine, scan.amendments, author_ids, read_amendment_attributes(zip_path),
                                      partition_key=f"{key_prefix}{SNAPSHOT_KEY}", profile=profile.name)
    if not out.amendments.ok:
        return out
    with engine.connect() as conn:
        index = PersonNameIndex.from_db(conn)
    for year in sorted(wanted):
        out.payments.append(load_payment_year(
            engine, zip_path, year=year, profile=profile, author_ids=author_ids, index=index,
            source_file=source_file, partition_key=f"{key_prefix}{year}", source_totals=scan.totals_for(year),
            allow_empty=year in scan.years_present))
    if all(p.ok for p in out.payments):
        out.pruned_amendments = prune_orphan_amendments(engine, year=prune_year)
        out.convenios = load_convenios(engine, zip_path, profile=profile, source_file=convenios_file,
                                       partition_key=f"{key_prefix}{SNAPSHOT_KEY}")
    return out


def download_cgu_zip(cache_dir: Path = DEFAULT_CACHE_DIR) -> Path:
    return download(CGU_ZIP_URL, cache_dir / "cgu" / "EmendasParlamentares.zip")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load CGU amendments (all types) into the v2 tables.")
    parser.add_argument("--years", nargs="+", type=int, default=list(DEFAULT_YEARS))
    parser.add_argument("--profile", default=None, help="data profile (default: DATA_PROFILE or profiles.yaml default)")
    parser.add_argument("--zip", type=Path, default=None, help="use this ZIP instead of downloading")
    parser.add_argument("--keep-zip", action="store_true", help="keep the downloaded ZIP after a successful load")
    args = parser.parse_args(argv)
    profile = get_profile(args.profile)
    engine = make_engine()
    result: CguLoadResult | None = None
    try:
        with advisory_lock(engine, LOCK_NAME):
            zip_path = args.zip or download_cgu_zip()
            result = load_cgu_amendments(engine, zip_path, years=args.years, profile=profile)
        for step in [result.authors, result.amendments, *result.payments, result.convenios]:
            if step is not None:
                log.info("%s %s %s: rows %d/%d, sum %s/%s, stats=%s, error=%s", step.source, step.partition_key,
                         step.status, step.persisted_rows, step.source_rows, step.persisted_sum, step.source_sum,
                         step.stats, step.error)
        log.info("profile %s, pruned amendments %d, ok=%s", profile.name, result.pruned_amendments, result.ok)
        if result.ok and args.zip is None and not args.keep_zip:
            zip_path.unlink(missing_ok=True)  # raw file holds masked CPFs and names of individuals
        refreshed = refresh_after_load(engine) if result.ok else False
    finally:
        engine.dispose()
    return 0 if result is not None and result.ok and refreshed else 1


if __name__ == "__main__":
    sys.exit(main())
