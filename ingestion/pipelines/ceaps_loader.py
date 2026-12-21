"""Senado CEAPS -> quota_expense (house='senado'), replace by year (ADR-019).

Source: adm.senado.gov.br despesas_ceaps/{year} (JSON list, one object per expense, unique
`id`). Only the reimbursed value exists (net_brl; gross/glosa/refund NULL). codSenador is
the Senado CodigoParlamentar; the mandate is the one whose period contains the competence
month (else the nearest, counted as mandate_period_fallback). `detalhamento` (passenger/staff
names) and supplier CPFs are never stored.
Run: python -m pipelines.ceaps_loader --years 2020 2021 2022 2023 2024 2025 2026
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import and_, text
from sqlalchemy.engine import Connection, Engine

from pipelines.http_cache import DEFAULT_CACHE_DIR, CachedHttp, JsonGetter
from pipelines.identity_resolution import MissingMandateError, pick_mandate
from pipelines.normalize import RowHasher, json_line_key, mask_cpf_runs, parse_amount, parse_source_date
from pipelines.partition_load import Partition, PartitionResult, StagedPartition, replace_partition
from pipelines.supplier_dim import (
    DEFAULT_AIRLINES, INDIVIDUAL, assign_supplier_ids, classify_supplier, is_alphanumeric_cnpj, refresh_supplier_names)
from pipelines.v2_read_model import refresh_after_load
from pipelines.v2_schema import make_engine, quota_expense

log = logging.getLogger("ceaps_loader")
CEAPS_URL = "https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{year}"
NO_HOLDER = "SEM IDENTIFICAÇÃO"


def fetch_ceaps_year(http: JsonGetter, year: int) -> list[dict]:
    data = http.get_json(CEAPS_URL.format(year=year), use_cache=False)
    if not isinstance(data, list):
        raise ValueError(f"CEAPS {year}: expected a JSON list, got {type(data).__name__}")
    return data


def redact_record(rec: dict) -> dict:
    """Copy of a CEAPS record that is safe to write to disk: no `detalhamento`, no CPF anywhere.
    An individual's cpfCnpj becomes None plus cpfCnpj_kind='cpf' (the marker classification
    uses, so redacted copies still classify as individual_aggregate); CPFs embedded in the
    supplier name (MEI names) are masked."""
    out = {k: v for k, v in rec.items() if k != "detalhamento"}
    digits = "".join(ch for ch in str(rec.get("cpfCnpj") or "") if ch.isdigit())
    if len(digits) == 11:
        out.update(cpfCnpj=None, cpfCnpj_kind="cpf")
    if isinstance(out.get("fornecedor"), str):
        out["fornecedor"] = mask_cpf_runs(out["fornecedor"])
    return out


def write_redacted_copy(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([redact_record(r) for r in records], ensure_ascii=False), encoding="utf-8")


def _text(raw: object) -> str | None:
    value = str(raw).strip() if raw is not None else ""
    return value or None


def parse_ceaps_records(records: list[dict], source_file: str,
                        airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> StagedPartition:
    hasher = RowHasher(source_file)
    stats: Counter = Counter()
    rows: list[dict] = []
    total = Decimal("0")
    for n, rec in enumerate(records, start=1):
        net = parse_amount(rec.get("valorReembolsado"))
        if net is None:
            raise ValueError(f"{source_file} record {n}: blank valorReembolsado")
        total += net
        year = int(rec["ano"])
        month = rec.get("mes")
        month = int(month) if month is not None and 1 <= int(month) <= 12 else None
        raw_date = _text(rec.get("data"))
        expense_date = parse_source_date(raw_date)
        if expense_date is None:
            stats["invalid_dates" if raw_date else "null_dates"] += 1
        code = _text(rec.get("codSenador"))
        if rec.get("cpfCnpj_kind") == "cpf":  # redacted copy: the CPF is gone, the marker remains
            supplier_key = INDIVIDUAL
        else:
            supplier_key = classify_supplier(rec.get("cpfCnpj"), rec.get("fornecedor"), rec.get("tipoDespesa"), airlines)
        stats[f"supplier_{supplier_key.kind}"] += 1
        if is_alphanumeric_cnpj(rec.get("cpfCnpj")):
            stats["alphanumeric_cnpj_rows"] += 1
        if code is None:
            stats["rows_without_mandate"] += 1
        if net < 0:
            stats["negative_rows"] += 1
        rows.append({
            "house": "senado",
            "_member": code,
            "_competence": date(year, month or 7, 15 if month else 1),
            "holder_label": None if code else (_text(rec.get("nomeSenador")) or NO_HOLDER),
            "year": year,
            "month": month,
            "expense_date": expense_date,
            "category": _text(rec.get("tipoDespesa")),
            "specification": None,
            "_supplier": supplier_key,
            "document_number": _text(rec.get("documento")),
            "document_type": _text(rec.get("tipoDocumento")),
            "installment": None,
            "source_document_id": _text(rec.get("id")),
            "gross_brl": None,
            "glosa_brl": None,
            "net_brl": net,
            "refund_brl": None,
            "source_file": source_file,
            "source_row_hash": hasher(json_line_key(rec)),
        })
    stats["duplicate_rows"] = hasher.duplicates
    return StagedPartition(rows, len(rows), total, dict(stats))


def resolve_senado_mandates(conn: Connection, rows: list[dict]) -> dict[str, int]:
    codes = sorted({r["_member"] for r in rows if r["_member"]})
    by_code: dict[str, list[tuple[int, date | None, date | None]]] = defaultdict(list)
    for mandate_id, code, start, end in conn.execute(text(
        "SELECT id, house_member_id, start_date, end_date FROM mandate "
        "WHERE house = 'senado' AND house_member_id = ANY(:codes)"
    ), {"codes": codes}):
        by_code[code].append((mandate_id, start, end))
    fallback = 0
    missing: set[str] = set()
    for row in rows:
        code, when = row.pop("_member"), row.pop("_competence")
        row["mandate_id"] = None
        if code is None:
            continue
        options = by_code.get(code)
        if not options:
            missing.add(code)
            continue
        row["mandate_id"], covered = pick_mandate(options, when)
        fallback += 0 if covered else 1
    if missing:
        raise MissingMandateError(
            f"{len(missing)} codSenador values have no Senado mandate; run the identity loaders first: {sorted(missing)[:20]}")
    return {"mandate_period_fallback": fallback}


def load_ceaps_year(engine: Engine, records: list[dict], *, year: int, source_file: str | None = None,
                    partition_key: str | None = None,
                    airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> PartitionResult:
    source_file = source_file or f"despesas_ceaps/{year}"
    partition = Partition(
        "ceaps", partition_key or str(year), quota_expense,
        and_(quota_expense.c.house == "senado", quota_expense.c.source_file == source_file))

    def stage(conn: Connection) -> StagedPartition:
        staged = parse_ceaps_records(records, source_file, airlines)
        staged.stats.update(resolve_senado_mandates(conn, staged.rows))
        assign_supplier_ids(conn, staged.rows)
        staged.stats["year_mismatch"] = sum(1 for r in staged.rows if r["year"] != year)
        return staged

    return replace_partition(engine, partition, stage, after_insert=lambda conn: refresh_supplier_names(
        conn, house="senado", source_file=source_file))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load Senado CEAPS years into quota_expense (v2).")
    parser.add_argument("--years", nargs="+", type=int, required=True)
    args = parser.parse_args(argv)
    engine = make_engine()
    http = CachedHttp()
    failures = 0
    try:
        for year in args.years:
            records = fetch_ceaps_year(http, year)
            write_redacted_copy(records, DEFAULT_CACHE_DIR / "ceaps" / f"{year}.json")
            result = load_ceaps_year(engine, records, year=year)
            log.info("CEAPS %d %s: rows %d/%d, net %s/%s, stats=%s, error=%s", year, result.status,
                     result.persisted_rows, result.source_rows, result.persisted_sum, result.source_sum,
                     result.stats, result.error)
            failures += 0 if result.ok else 1
        if not failures:
            failures += 0 if refresh_after_load(engine) else 1
    finally:
        engine.dispose()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
