"""Guard of the legacy table drop (P3-7, ADR-022 §6 / CC-4): used only by Alembic migration 014.

The drop is destructive and its downgrade can rebuild the empty legacy structure but never the data,
so after it rollback is restore-from-backup into a new database (`make restore`). The migration
therefore refuses to run unless all of the following hold, and it prints what it will drop first:

1. **Nothing to lose, or a fresh backup of exactly this state.** Either every legacy relation is
   empty (a fresh stack: nothing to back up), or `LEGACY_DROP_BACKUP` names a PostgreSQL custom-format
   dump (`make backup`, magic bytes ``PGDMP``) that is at most `LEGACY_DROP_BACKUP_MAX_AGE_HOURS`
   (default 24) old and whose `make backup` fingerprint (`<dump stem>.fingerprint.tsv`) matches this
   database now: same `alembic_version`, same row count for every table and materialised view it
   lists. The match proves the dump was taken of this database and that nothing was loaded since.
   `LEGACY_DROP_SKIP_BACKUP_CHECK=1` is the explicit override (throw-away stacks only).
2. **Not the owner's live database, unless said so.** A database named `cotagraph` (the app's default
   name, which the owner's live app uses) that holds real, non-sentinel data looks like the live app:
   the drop refuses there unless `LEGACY_DROP_ALLOW_LIVE=1`. Rehearsal stacks use another database
   name (`POSTGRES_DB`) or the override.

`make retire-legacy` (docs/infrastructure/local_dev.md, "Legacy retirement runbook (P3-7)") sets the
backup path; the migration is never run by app start, `make migrate` or the v2 refresh chain on a
database whose legacy tables hold data, because the guard refuses there.
"""
from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

# Drop order: the aggregate first (it reads the tables), then the tables holding foreign keys.
LEGACY_RELATIONS: tuple[tuple[str, str], ...] = (
    ("company_totals", "materialized view"),
    ("amendments", "table"),
    ("ceap_expenses", "table"),
    ("deputies", "table"),
    ("beneficiaries", "table"),
    ("sync_logs", "table"),
)

LIVE_DATABASE_NAME = "cotagraph"
DEFAULT_MAX_AGE_HOURS = 24.0
DUMP_MAGIC = b"PGDMP"

ENV_BACKUP = "LEGACY_DROP_BACKUP"
ENV_MAX_AGE = "LEGACY_DROP_BACKUP_MAX_AGE_HOURS"
ENV_SKIP_BACKUP = "LEGACY_DROP_SKIP_BACKUP_CHECK"
ENV_ALLOW_LIVE = "LEGACY_DROP_ALLOW_LIVE"


class LegacyDropRefused(RuntimeError):
    """The guard refused the drop; the message says why and how to proceed."""


@dataclass(frozen=True)
class LegacyRelation:
    name: str
    kind: str
    rows: int
    size: str


def _flag(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in {"1", "true", "yes"}


def legacy_relations(conn: Connection) -> list[LegacyRelation]:
    """The legacy relations that still exist, with row count and on-disk size, in drop order."""
    found = []
    for name, kind in LEGACY_RELATIONS:
        if conn.execute(text("SELECT to_regclass(:n)"), {"n": f"public.{name}"}).scalar() is None:
            continue
        rows = conn.execute(text(f'SELECT count(*) FROM public."{name}"')).scalar_one()
        size = conn.execute(text("SELECT pg_size_pretty(pg_total_relation_size(CAST(:n AS regclass)))"),
                            {"n": f"public.{name}"}).scalar_one()
        found.append(LegacyRelation(name, kind, rows, size))
    return found


def live_reason(conn: Connection, relations: list[LegacyRelation], live_database: str = LIVE_DATABASE_NAME) -> str | None:
    """Why this database looks like the owner's live app, or None."""
    database = conn.execute(text("SELECT current_database()")).scalar_one()
    if database != live_database:
        return None
    real_people = 0
    if conn.execute(text("SELECT to_regclass('public.person')")).scalar() is not None:
        real_people = conn.execute(text(
            "SELECT count(*) FROM person WHERE civil_name_norm NOT LIKE 'ZZTEST%'")).scalar_one()
    legacy_rows = sum(r.rows for r in relations)
    if real_people == 0 and legacy_rows == 0:
        return None
    return (f"database '{database}' (the app's default name) holds real data "
            f"({real_people} non-sentinel people, {legacy_rows} legacy rows)")


def read_fingerprint(path: Path) -> tuple[str | None, dict[str, int]]:
    """`make backup`'s fingerprint: (alembic_version, {relation: row count})."""
    version, rows = None, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if fields[0] == "alembic_version" and len(fields) >= 2:
            version = fields[1]
        elif fields[0] == "rows" and len(fields) >= 3:
            rows[fields[1]] = int(fields[2])
    return version, rows


def fingerprint_path(dump: Path) -> Path:
    return dump.with_name(f"{dump.stem}.fingerprint.tsv")


def current_counts(conn: Connection, names: list[str]) -> dict[str, int | None]:
    counts: dict[str, int | None] = {}
    for name in names:
        if conn.execute(text("SELECT to_regclass(:n)"), {"n": f"public.{name}"}).scalar() is None:
            counts[name] = None
        else:
            counts[name] = conn.execute(text(f'SELECT count(*) FROM public."{name}"')).scalar_one()
    return counts


def backup_problems(
    dump: str | None,
    *,
    version: str,
    counts_now: Callable[[list[str]], dict[str, int | None]],
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    now: float | None = None,
) -> list[str]:
    """Everything that stops `dump` from proving a fresh backup of this database state ([] = ok)."""
    if not dump:
        return [f"{ENV_BACKUP} is not set (make retire-legacy sets it to the newest `make backup` dump)"]
    path = Path(dump)
    if not path.is_file():
        return [f"backup {dump} does not exist (is the backup directory mounted?)"]
    problems = []
    with path.open("rb") as fh:
        if fh.read(len(DUMP_MAGIC)) != DUMP_MAGIC:
            problems.append(f"backup {dump} is not a PostgreSQL custom-format dump (pg_dump -Fc)")
    age_hours = ((now if now is not None else time.time()) - path.stat().st_mtime) / 3600
    if age_hours > max_age_hours:
        problems.append(f"backup {dump} is {age_hours:.1f} h old (limit {max_age_hours:g} h): take a fresh `make backup`")
    fingerprint = fingerprint_path(path)
    if not fingerprint.is_file():
        problems.append(f"fingerprint {fingerprint} is missing (`make backup` writes it next to the dump)")
        return problems
    fp_version, fp_rows = read_fingerprint(fingerprint)
    if fp_version != version:
        problems.append(f"backup is of schema version {fp_version}, this database is at {version}")
    now_rows = counts_now(sorted(fp_rows))
    changed = [f"{name}: backup {fp_rows[name]} rows, now {now_rows[name]}"
               for name in sorted(fp_rows) if now_rows[name] != fp_rows[name]]
    if changed:
        problems.append("the database changed since the backup (take a fresh `make backup`): " + "; ".join(changed))
    return problems


def describe(relations: list[LegacyRelation]) -> str:
    if not relations:
        return "legacy retirement: no legacy relation exists (nothing to drop)"
    lines = ["legacy retirement (migration 014) will DROP:"]
    lines += [f"  {r.kind:<17} {r.name:<15} {r.rows:>9} rows  {r.size}" for r in relations]
    return "\n".join(lines)


def authorize(
    conn: Connection,
    env: Mapping[str, str] | None = None,
    *,
    now: float | None = None,
    live_database: str = LIVE_DATABASE_NAME,
) -> str:
    """Return the report of what will be dropped, or raise `LegacyDropRefused`."""
    env = os.environ if env is None else env
    relations = legacy_relations(conn)
    report = [describe(relations)]
    refusals = []

    reason = live_reason(conn, relations, live_database)
    if reason and not _flag(env, ENV_ALLOW_LIVE):
        refusals.append(f"this looks like the owner's live database: {reason}. Set {ENV_ALLOW_LIVE}=1 only "
                        "for the decided live retirement (after the verified v2 refresh and a fresh backup)")
    elif reason:
        report.append(f"{ENV_ALLOW_LIVE}=1: proceeding on a live-looking database ({reason})")

    if any(r.rows for r in relations):
        if _flag(env, ENV_SKIP_BACKUP):
            report.append(f"{ENV_SKIP_BACKUP}=1: dropping WITHOUT a verified backup")
        else:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            max_age = float(env.get(ENV_MAX_AGE) or DEFAULT_MAX_AGE_HOURS)
            problems = backup_problems(env.get(ENV_BACKUP), version=version, max_age_hours=max_age, now=now,
                                       counts_now=lambda names: current_counts(conn, names))
            if problems:
                refusals += problems
            else:
                report.append(f"verified backup: {env.get(ENV_BACKUP)} (fingerprint matches this database)")
    else:
        report.append("every legacy relation is empty: no backup needed")

    if refusals:
        raise LegacyDropRefused("\n".join(report + ["REFUSED -- nothing was dropped:"] + [f"  - {r}" for r in refusals]
                                          + ["Runbook: docs/infrastructure/local_dev.md, 'Legacy retirement runbook (P3-7)'"]))
    return "\n".join(report)


def main() -> int:
    """`make retire-legacy-plan`: print what migration 014 would drop and whether the guard allows it.
    Read-only: never drops anything. Exit 0 = the drop would proceed, 3 = it would be refused."""
    import sys

    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings

    url = settings.database_url
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg2://" + url[len(prefix):]
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as conn:
            database = conn.execute(text("SELECT current_database()")).scalar_one()
            print(f"target database: {database} (backup: {os.environ.get(ENV_BACKUP) or 'none given'})")
            try:
                print(authorize(conn))
                print("plan only: run `make retire-legacy` to drop")
                return 0
            except LegacyDropRefused as refused:
                print(refused, file=sys.stderr)
                return 3
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
