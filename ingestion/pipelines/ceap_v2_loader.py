"""CEAP v2: Câmara annual ZIPs -> quota_expense (house='camara'), replace by year (ADR-019).

Every CSV line becomes one row: signed values (refunds kept), gross/glosa/net/refund,
document number/type/installment, DATE (invalid -> NULL, counted), the supplier dimension,
and leadership quotas (no ideCadastro) with holder_label instead of a mandate. The
partition (house='camara', source_file='Ano-<year>.csv.zip') is replaced and reconciled
in one transaction. Never stored: the deputy CPF column, passenger names/routes, supplier CPFs.
Run: python -m pipelines.ceap_v2_loader --years 2020 2021 2022 2023 2024 2025 2026
"""
from __future__ import annotations

import argparse
import csv
import io
import logging
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import and_, text
from sqlalchemy.engine import Connection, Engine

from pipelines.http_cache import DEFAULT_CACHE_DIR, download
from pipelines.identity_resolution import MissingMandateError, legislature_for_start_year, pick_mandate
from pipelines.normalize import RowHasher, csv_line_key, parse_amount, parse_source_date
from pipelines.partition_load import Partition, PartitionResult, StagedPartition, replace_partition
from pipelines.supplier_dim import (
    DEFAULT_AIRLINES, assign_supplier_ids, classify_supplier, is_alphanumeric_cnpj, refresh_supplier_names)
from pipelines.v2_read_model import refresh_after_load
from pipelines.v2_schema import make_engine, quota_expense

log = logging.getLogger("ceap_v2_loader")
CEAP_ZIP_URL = "http://www.camara.leg.br/cotas/Ano-{year}.csv.zip"
NO_HOLDER = "SEM IDENTIFICAÇÃO"


def _int_or_none(raw: object) -> int | None:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _text(raw: str | None) -> str | None:
    value = (raw or "").strip()
    return value or None


def parse_ceap_rows(reader: csv.DictReader, source_file: str,
                    airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> StagedPartition:
    fieldnames = list(reader.fieldnames or [])
    hasher = RowHasher(source_file)
    stats: Counter = Counter()
    rows: list[dict] = []
    total = Decimal("0")
    for line_no, raw in enumerate(reader, start=2):
        net = parse_amount(raw.get("vlrLiquido"))
        if net is None:
            raise ValueError(f"{source_file} line {line_no}: blank vlrLiquido")
        total += net
        year = _int_or_none(raw.get("numAno"))
        if year is None:
            raise ValueError(f"{source_file} line {line_no}: blank numAno")
        month = _int_or_none(raw.get("numMes"))
        if month is not None and not 1 <= month <= 12:
            stats["invalid_months"] += 1
            month = None
        raw_date = (raw.get("datEmissao") or "").strip()
        expense_date = parse_source_date(raw_date)
        if expense_date is None:
            stats["invalid_dates" if raw_date else "null_dates"] += 1
        member = _text(raw.get("ideCadastro"))
        legislature = _int_or_none(raw.get("codLegislatura")) or legislature_for_start_year(_int_or_none(raw.get("nuLegislatura")))
        supplier_key = classify_supplier(raw.get("txtCNPJCPF"), raw.get("txtFornecedor"), raw.get("txtDescricao"), airlines)
        stats[f"supplier_{supplier_key.kind}"] += 1
        if is_alphanumeric_cnpj(raw.get("txtCNPJCPF")):
            stats["alphanumeric_cnpj_rows"] += 1
        if member is None:
            stats["rows_without_mandate"] += 1
        if net < 0:
            stats["negative_rows"] += 1
        rows.append({
            "house": "camara",
            "_member": member,
            "_legislature": legislature,
            "holder_label": None if member else (_text(raw.get("txNomeParlamentar")) or NO_HOLDER),
            "year": year,
            "month": month,
            "expense_date": expense_date,
            "category": _text(raw.get("txtDescricao")),
            "specification": _text(raw.get("txtDescricaoEspecificacao")),
            "_supplier": supplier_key,
            "document_number": _text(raw.get("txtNumero")),
            "document_type": _text(raw.get("indTipoDocumento")),
            "installment": _int_or_none(raw.get("numParcela")),
            "source_document_id": _text(raw.get("ideDocumento")),
            "gross_brl": parse_amount(raw.get("vlrDocumento")),
            "glosa_brl": parse_amount(raw.get("vlrGlosa")),
            "net_brl": net,
            "refund_brl": parse_amount(raw.get("vlrRestituicao")),
            "source_file": source_file,
            "source_row_hash": hasher(csv_line_key(raw, fieldnames)),
        })
    stats["duplicate_rows"] = hasher.duplicates
    return StagedPartition(rows, len(rows), total, dict(stats))


def read_ceap_zip(zip_path: Path, source_file: str,
                  airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> StagedPartition:
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(csv_name) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""), delimiter=";")
            return parse_ceap_rows(reader, source_file, airlines)


def resolve_camara_mandates(conn: Connection, rows: list[dict]) -> dict[str, int]:
    """Attach each row to its Câmara mandate. The source legislature label is trusted when the
    member has a mandate in it; near a legislature boundary it can disagree with the mandate
    periods (2023: data_quality.md), so the member's mandate covering the competence month, else
    the nearest in time, is used and counted. Fails only for members with no Câmara mandate."""
    members = sorted({r["_member"] for r in rows if r["_member"]})
    exact: dict[tuple[str, int | None], int] = {}
    by_member: dict[str, list[tuple[int, date | None, date | None]]] = defaultdict(list)
    for mandate_id, member, legislature, start, end in conn.execute(text(
        "SELECT id, house_member_id, legislature, start_date, end_date FROM mandate "
        "WHERE house = 'camara' AND house_member_id = ANY(:ids)"
    ), {"ids": members}):
        exact[(member, legislature)] = mandate_id
        by_member[member].append((mandate_id, start, end))
    missing: set[str] = set()
    fallback = 0
    for row in rows:
        member, legislature = row.pop("_member"), row.pop("_legislature")
        row["mandate_id"] = None
        if member is None:
            continue
        mandate_id = exact.get((member, legislature))
        if mandate_id is None:
            if member not in by_member:
                missing.add(member)
                continue
            when = date(row["year"], row["month"] or 7, 15 if row["month"] else 1)
            mandate_id, _covered = pick_mandate(by_member[member], when)
            fallback += 1
        row["mandate_id"] = mandate_id
    if missing:
        raise MissingMandateError(
            f"{len(missing)} ideCadastro values have no Câmara mandate; run the identity "
            f"loaders first: {sorted(missing)[:20]}")
    return {"mandate_legislature_fallback": fallback}


def load_ceap_year(engine: Engine, zip_path: Path, *, year: int, source_file: str | None = None,
                   partition_key: str | None = None,
                   airlines: tuple[tuple[str, str], ...] = DEFAULT_AIRLINES) -> PartitionResult:
    source_file = source_file or f"Ano-{year}.csv.zip"
    partition = Partition(
        "ceap", partition_key or str(year), quota_expense,
        and_(quota_expense.c.house == "camara", quota_expense.c.source_file == source_file))

    def stage(conn: Connection) -> StagedPartition:
        staged = read_ceap_zip(zip_path, source_file, airlines)
        staged.stats.update(resolve_camara_mandates(conn, staged.rows))
        assign_supplier_ids(conn, staged.rows)
        staged.stats["year_mismatch"] = sum(1 for r in staged.rows if r["year"] != year)
        return staged

    return replace_partition(engine, partition, stage, after_insert=lambda conn: refresh_supplier_names(
        conn, house="camara", source_file=source_file))


def download_ceap_zip(year: int, cache_dir: Path = DEFAULT_CACHE_DIR) -> Path:
    return download(CEAP_ZIP_URL.format(year=year), cache_dir / "ceap" / f"Ano-{year}.csv.zip")


def discard_zip_if_loaded(result: PartitionResult, zip_path: Path) -> bool:
    """Delete the raw source ZIP after a successful load (re-download is cheap; the raw file
    holds CPFs). A failed load keeps it for inspection. Returns True when deleted."""
    if not result.ok:
        return False
    zip_path.unlink(missing_ok=True)
    return True


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load Câmara CEAP years into quota_expense (v2).")
    parser.add_argument("--years", nargs="+", type=int, required=True)
    args = parser.parse_args(argv)
    engine = make_engine()
    failures = 0
    try:
        for year in args.years:
            zip_path = download_ceap_zip(year)
            result = load_ceap_year(engine, zip_path, year=year)
            discard_zip_if_loaded(result, zip_path)
            log.info("CEAP %d %s: rows %d/%d, net %s/%s, stats=%s, error=%s", year, result.status,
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
