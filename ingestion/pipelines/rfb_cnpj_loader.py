"""Receita Federal CNPJ registry + QSA for the supplier universe (ADR-028, ADR-030): supplier_registry, supplier_partner, registry_lookup.

One run loads one monthly release ("YYYY-MM", default: the newest folder of the RFB's public share):
1. list the share over WebDAV (PROPFIND, the share token as the basic-auth user) and plan the ZIPs of the release:
   Empresas, Estabelecimentos and Socios (ten parts each) plus the five lookup tables; `Simples.zip` is never read;
2. read the supplier universe (`supplier.cnpj IS NOT NULL`, ~105 k) and stream the release **one ZIP at a time**
   (download to `.cache/rfb/<snapshot>/`, parse; a complete cached ZIP is reused, the ZIPs are deleted once the load
   succeeded): only records whose 8-digit root is in the universe are kept (the
   Estabelecimentos lines of a supplier's own CNPJ and the head office of its root), so memory holds ~110 k keys;
3. build one registry row per supplier found in Empresas (establishment-level fields come from the supplier's own
   CNPJ while opening_date comes from the head office; ADR-030), its partners exactly as published, and the lookup labels;
   mask CPFs that MEI names embed;
4. one `replace_partition` (source 'rfb_cnpj', key = the snapshot): the three tables are replaced in one transaction,
   rows and share-capital sum are reconciled, and a privacy gate scans every stored text column for 11-digit runs
   and rolls the whole load back on a hit. The previous rows stay on any failure.
The whole run holds the advisory lock 'rfb_cnpj'. Scope of a replace: rows whose snapshot is a sentinel ('TEST-...')
when the load's snapshot is one, else every non-sentinel row - so tests never touch a real load.
Run: python -m pipelines.rfb_cnpj_loader [--snapshot 2026-10] [--profile full] [--dir PATH]
Optional private local output for extra CNPJs (no DB writes): [--extra-cnpj CNPJ ...] [--extra-cnpjs-file PATH] --extra-out PATH
Read-only candidate lookup by name (no DB access): --find-name QUERY [--find-name ...] [--dir PATH | --snapshot YYYY-MM]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Iterator, Protocol
from urllib.parse import quote, unquote, urlsplit

import httpx
from sqlalchemy import insert, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql.elements import ColumnElement

from pipelines.http_cache import DEFAULT_CACHE_DIR
from pipelines.normalize import RowHasher, mask_cpf_runs, normalize_civil_name, row_hash
from pipelines.partition_load import (
    Partition, PartitionResult, ReconciliationError, StagedPartition, advisory_lock, replace_partition,
)
from pipelines.profiles import DataProfile, get_profile
from pipelines.rfb_cnpj_reader import (
    COMPANY_SIZE, LOOKUP_KINDS, REGISTRATION_STATUS, CompanyRow, EstablishmentRow, PartnerRow,
    RowCounter, iter_companies, iter_companies_by_name, iter_establishments, iter_establishments_for_roots,
    iter_partners, read_lookup, sanitize_partner_document,
)
from pipelines.v2_schema import make_engine, registry_lookup, supplier_partner, supplier_registry

log = logging.getLogger("rfb_cnpj_loader")
SOURCE = "rfb_cnpj"
LOCK_NAME = "rfb_cnpj"
SENTINEL_PREFIX = "TEST-"
TABLE_GROUPS = ("Empresas", "Estabelecimentos", "Socios")
LOOKUP_ZIPS = {f"{name}.zip": kind for name, kind in LOOKUP_KINDS.items()}
DEFAULT_WEBDAV_URL = "https://arquivos.receitafederal.gov.br/public.php/webdav"
DEFAULT_SHARE_TOKEN = "gn672Ad4CF8N6TK"      # the public share's token (not a secret); the basic-auth user, empty password
DEFAULT_CNPJ_PATH = "Dados/Cadastros/CNPJ"
_SNAPSHOT = re.compile(r"\d{4}-\d{2}")
_PART = re.compile(r"(Empresas|Estabelecimentos|Socios)(\d+)\.zip")
_CNPJ_PUNCT = re.compile(r"[.\-/\s]")
_CNPJ_14 = re.compile(r"[0-9]{14}")
_CPF_RUN_RE = re.compile(r"(?<![0-9])([0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2})(?![0-9])")
_CPF_MASK_RE = re.compile(r"^\*\*\*[0-9]{6}\*\*$")
_LEGAL_DOC_RE = re.compile(r"^([0-9]{8}|[0-9]{14})$")
_DISPLAY_WS = re.compile(r"[\r\n\t]+")
_PARTNER_KINDS = frozenset({"legal_entity", "natural_person", "foreign"})
_EXTRA_TEXT_FIELDS = ("legal_name", "legal_nature", "company_size", "registration_status", "cnae_main", "uf", "municipality")
DOWNLOAD_ATTEMPTS = 3
# A CPF in running text: 11 digits not part of a longer number, or ###.###.###-## (the scope of normalize.mask_cpf_runs).
_CPF_RUN_SQL = r"(^|[^0-9])([0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2})([^0-9]|$)"


class ReleaseError(Exception):
    """The release folder is incomplete, unreachable or a download is damaged."""


class PrivacyGateError(ReconciliationError):
    """A stored text column holds what looks like a CPF; the whole load is rolled back."""


# --- release sources -----------------------------------------------------------------------------------------

class ReleaseSource(Protocol):
    def names(self) -> set[str]: ...
    def open(self, name: str): ...        # context manager yielding the ZIP's local Path


class LocalRelease:
    """A directory that already holds the release's ZIPs (tests; a manual download). Files are never deleted."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def names(self) -> set[str]:
        return {p.name for p in self.directory.glob("*.zip")}

    @contextmanager
    def open(self, name: str) -> Iterator[Path]:
        yield self.directory / name


@dataclass(frozen=True)
class RfbShare:
    """Where the RFB publishes the release: a Nextcloud public share reached over WebDAV. All three values are settings
    (RFB_WEBDAV_URL, RFB_SHARE_TOKEN, RFB_CNPJ_PATH) because the location has moved before (ADR-028)."""
    base_url: str = DEFAULT_WEBDAV_URL
    token: str = DEFAULT_SHARE_TOKEN
    path: str = DEFAULT_CNPJ_PATH

    @classmethod
    def from_env(cls) -> "RfbShare":
        return cls(os.environ.get("RFB_WEBDAV_URL", DEFAULT_WEBDAV_URL), os.environ.get("RFB_SHARE_TOKEN", DEFAULT_SHARE_TOKEN),
                   os.environ.get("RFB_CNPJ_PATH", DEFAULT_CNPJ_PATH))

    @property
    def auth(self) -> tuple[str, str]:
        return (self.token, "")

    def folder_url(self, snapshot: str | None = None) -> str:
        parts = [self.base_url.rstrip("/"), quote(self.path.strip("/"), safe="/")]
        if snapshot:
            parts.append(quote(snapshot, safe=""))
        return "/".join(parts)


@dataclass(frozen=True)
class DavEntry:
    name: str
    is_dir: bool
    size: int | None
    last_modified: str | None
    is_self: bool = False


_NS = {"d": "DAV:"}


def propfind(client: httpx.Client, share: RfbShare, url: str) -> list[DavEntry]:
    """Depth-1 PROPFIND; the collection itself comes back flagged is_self. Names are URL-decoded."""
    try:
        resp = client.request("PROPFIND", url, headers={"Depth": "1"}, auth=share.auth)
    except httpx.HTTPError as exc:
        raise ReleaseError(f"cannot reach the RFB share at {url}: {exc}") from exc
    if resp.status_code != 207:
        raise ReleaseError(f"PROPFIND {url} answered HTTP {resp.status_code} (expected 207); did the share move?")
    requested = unquote(urlsplit(url).path).rstrip("/")
    entries = []
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise ReleaseError(f"PROPFIND {url} returned unparseable XML") from exc
    for node in root.findall("d:response", _NS):
        href = unquote(node.findtext("d:href", default="", namespaces=_NS))
        prop = node.find("d:propstat/d:prop", _NS)
        if prop is None:
            continue
        size = prop.findtext("d:getcontentlength", namespaces=_NS)
        entries.append(DavEntry(
            name=href.rstrip("/").rsplit("/", 1)[-1], is_dir=prop.find("d:resourcetype/d:collection", _NS) is not None,
            size=int(size) if size and size.isdigit() else None, last_modified=prop.findtext("d:getlastmodified", namespaces=_NS),
            is_self=href.rstrip("/") == requested))
    return entries


def list_snapshots(client: httpx.Client, share: RfbShare) -> list[tuple[str, str | None]]:
    """(YYYY-MM, last modified) of every monthly folder, oldest first."""
    found = [(e.name, e.last_modified) for e in propfind(client, share, share.folder_url())
             if e.is_dir and not e.is_self and _SNAPSHOT.fullmatch(e.name)]
    return sorted(found)


def newest_snapshot(client: httpx.Client, share: RfbShare) -> str:
    snapshots = list_snapshots(client, share)
    if not snapshots:
        raise ReleaseError(f"no YYYY-MM folder under {share.folder_url()}")
    return snapshots[-1][0]


class WebDavRelease:
    """One monthly folder of the share. `open` makes a ZIP available in the cache: a complete one (its size equals the share
    listing) is reused, otherwise it is downloaded (atomic, size-checked) - so a retry after a failed run never downloads
    a ZIP twice. The ZIPs stay until `cleanup()` (called once the whole load succeeded), so the disk holds up to the whole
    release (7.5 GB)."""

    def __init__(self, client: httpx.Client, share: RfbShare, snapshot: str, cache_dir: Path):
        self.client, self.share, self.snapshot = client, share, snapshot
        self.cache_dir = Path(cache_dir) / "rfb" / snapshot
        self._entries = {e.name: e for e in propfind(client, share, share.folder_url(snapshot))}
        self._self = next((e for e in self._entries.values() if e.is_self), None)

    @property
    def folder_last_modified(self) -> str | None:
        return self._self.last_modified if self._self else None

    def names(self) -> set[str]:
        return {n for n, e in self._entries.items() if not e.is_dir and n.endswith(".zip")}

    @contextmanager
    def open(self, name: str) -> Iterator[Path]:
        entry = self._entries[name]
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        dest, part = self.cache_dir / name, self.cache_dir / f"{name}.part"
        try:
            if self._is_complete(dest, entry):
                log.info("reusing the cached %s (%d bytes)", name, dest.stat().st_size)
            else:
                dest.unlink(missing_ok=True)
                self._download(f"{self.share.folder_url(self.snapshot)}/{quote(name)}", part, entry)
                part.replace(dest)
            yield dest
        finally:
            part.unlink(missing_ok=True)

    @staticmethod
    def _is_complete(dest: Path, entry: DavEntry) -> bool:
        """A cached ZIP is trusted only when the share lists its size and the file has exactly that size."""
        return entry.size is not None and dest.is_file() and dest.stat().st_size == entry.size

    def cleanup(self) -> None:
        """Delete this snapshot's cached ZIPs and part files (after the load succeeded); the folder goes when empty."""
        for path in [*self.cache_dir.glob("*.zip"), *self.cache_dir.glob("*.part")]:
            path.unlink(missing_ok=True)
        try:
            self.cache_dir.rmdir()
        except OSError:
            pass

    def _download(self, url: str, part: Path, entry: DavEntry) -> None:
        for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
            try:
                written = 0
                with self.client.stream("GET", url, auth=self.share.auth) as resp:
                    resp.raise_for_status()
                    with part.open("wb") as fh:
                        for chunk in resp.iter_bytes(1 << 20):
                            fh.write(chunk)
                            written += len(chunk)
                if entry.size is not None and written != entry.size:
                    raise ReleaseError(f"{entry.name}: downloaded {written} bytes, the share lists size {entry.size}")
                log.info("downloaded %s (%d bytes)", entry.name, written)
                return
            except (httpx.TransportError, httpx.HTTPStatusError, ReleaseError) as exc:
                if attempt < DOWNLOAD_ATTEMPTS:
                    log.warning("download of %s failed (attempt %d): %s", entry.name, attempt, exc)
                    continue
                if isinstance(exc, ReleaseError):
                    raise
                raise ReleaseError(f"download of {entry.name} failed: {exc}") from exc


def make_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(connect=30.0, read=600.0, write=60.0, pool=60.0), follow_redirects=True)


# --- planning ------------------------------------------------------------------------------------------------

def plan_files(names: set[str], *, partners: bool) -> dict[str, list[str]]:
    """Group -> ZIP names in part order ('Empresas', 'Estabelecimentos', 'Socios' when partners are on, 'lookups').
    A missing table group or lookup fails the run before anything is downloaded."""
    groups = ("Empresas", "Estabelecimentos") + (("Socios",) if partners else ())
    plan: dict[str, list[str]] = {}
    for group in groups:
        parts = sorted((n for n in names if (m := _PART.fullmatch(n)) and m.group(1) == group),
                       key=lambda n: int(_PART.fullmatch(n).group(2)))
        if not parts:
            raise ReleaseError(f"release has no {group}*.zip")
        plan[group] = parts
    missing = sorted(set(LOOKUP_ZIPS) - names)
    if missing:
        raise ReleaseError(f"release lacks the lookup files {missing}")
    plan["lookups"] = sorted(LOOKUP_ZIPS)
    return plan


def plan_find_files(names: set[str]) -> dict[str, list[str]]:
    """Minimal file plan for read-only name lookup: Empresas, Estabelecimentos and Municipios.zip only."""
    plan: dict[str, list[str]] = {}
    for group in ("Empresas", "Estabelecimentos"):
        parts = sorted((n for n in names if (m := _PART.fullmatch(n)) and m.group(1) == group),
                       key=lambda n: int(_PART.fullmatch(n).group(2)))
        if not parts:
            raise ReleaseError(f"release has no {group}*.zip")
        plan[group] = parts
    if "Municipios.zip" not in names:
        raise ReleaseError("release lacks the lookup files ['Municipios.zip']")
    plan["lookups"] = ["Municipios.zip"]
    return plan


# --- optional extra CNPJs (private local output, outside the repository) -------------------------------------

def parse_extra_cnpj(raw: str) -> str:
    """Strip CNPJ punctuation/whitespace and require 14 digits."""
    digits = _CNPJ_PUNCT.sub("", raw)
    if not _CNPJ_14.fullmatch(digits):
        raise ValueError(f"extra CNPJ must have 14 digits, got {raw!r}")
    return digits


def normalize_extra_cnpjs(raw_cnpjs: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in raw_cnpjs:
        cnpj = parse_extra_cnpj(raw)
        if cnpj not in seen:
            seen.add(cnpj)
            out.append(cnpj)
    return out


def read_extra_cnpjs_file(path: Path) -> list[str]:
    """Read one CNPJ per line from a local operator file (blank lines and `#` comments ignored)."""
    raw_items: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        body = line.split("#", 1)[0].strip()
        if body:
            raw_items.append(body)
    return normalize_extra_cnpjs(raw_items)


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".git").exists():
            return parent
    return here.parents[1]


def _assert_outside_repo(path: Path) -> Path:
    resolved = Path(path).resolve()
    root = _repo_root()
    if resolved == root or resolved.is_relative_to(root):
        raise ValueError(f"extra output path must be outside the repository: {path}")
    return resolved


def _validate_extra_args(extra_cnpjs: Sequence[str], extra_out: Path | None) -> tuple[list[str], Path | None]:
    normalized = normalize_extra_cnpjs(extra_cnpjs)
    if normalized and extra_out is None:
        raise ValueError("--extra-out is required when extra CNPJs are provided")
    if extra_out is not None and not normalized:
        raise ValueError("at least one extra CNPJ is required when --extra-out is provided")
    return normalized, (_assert_outside_repo(extra_out) if extra_out is not None else None)


def snapshot_scope(column: ColumnElement, snapshot: str) -> ColumnElement:
    """Rows a load of `snapshot` replaces: every sentinel row for a sentinel snapshot, every real row otherwise."""
    return column.like(f"{SENTINEL_PREFIX}%") if snapshot.startswith(SENTINEL_PREFIX) else ~column.like(f"{SENTINEL_PREFIX}%")


def _scope_sql(snapshot: str) -> str:
    return "snapshot LIKE 'TEST-%'" if snapshot.startswith(SENTINEL_PREFIX) else "snapshot NOT LIKE 'TEST-%'"


# --- building rows --------------------------------------------------------------------------------------------

def supplier_universe(engine: Engine, cnpj_prefix: str | None = None) -> list[tuple[int, str]]:
    """(supplier id, 14-digit CNPJ) of every supplier with a CNPJ. cnpj_prefix scopes tests to sentinel suppliers."""
    sql = "SELECT id, cnpj FROM supplier WHERE cnpj IS NOT NULL" + (" AND cnpj LIKE :p" if cnpj_prefix else "") + " ORDER BY id"
    with engine.connect() as conn:
        return [(r[0], r[1]) for r in conn.execute(text(sql), {"p": f"{cnpj_prefix}%"} if cnpj_prefix else {})]


@dataclass
class Scan:
    companies: dict[str, CompanyRow]
    own: dict[str, EstablishmentRow]          # by 14-digit CNPJ
    headquarters: dict[str, EstablishmentRow]  # by root
    partners: dict[str, list[PartnerRow]]      # by root
    lookups: dict[str, dict[str, str]]         # kind -> code -> label
    file_rows: Counter


def scan_release(source: ReleaseSource, plan: dict[str, list[str]], universe: list[tuple[int, str]],
                 extra_cnpjs: Sequence[str] = ()) -> Scan:
    """Stream every ZIP once (one at a time through `source.open`) keeping the supplier universe and any extra CNPJs."""
    roots = frozenset(cnpj[:8] for _, cnpj in universe) | frozenset(cnpj[:8] for cnpj in extra_cnpjs)
    cnpjs = frozenset(cnpj for _, cnpj in universe) | frozenset(cnpj for cnpj in extra_cnpjs)
    scan = Scan({}, {}, {}, defaultdict(list), {}, Counter())
    for name in plan["lookups"]:
        with source.open(name) as path:
            scan.lookups[LOOKUP_ZIPS[name]] = read_lookup(path)
    for name in plan["Empresas"]:
        counter = RowCounter()
        with source.open(name) as path:
            for row in iter_companies(path, roots, counter):
                if row.cnpj_basico in scan.companies:
                    raise ReleaseError(f"Empresas lists root {row.cnpj_basico} twice")
                scan.companies[row.cnpj_basico] = row
        scan.file_rows["empresas_rows"] += counter.rows
        log.info("%s: %d lines, %d companies kept so far", name, counter.rows, len(scan.companies))
    for name in plan["Estabelecimentos"]:
        counter = RowCounter()
        with source.open(name) as path:
            for row in iter_establishments(path, roots, cnpjs, counter):
                scan.own[row.cnpj] = row
                if row.is_headquarters:
                    scan.headquarters[row.cnpj_basico] = row
        scan.file_rows["estabelecimentos_rows"] += counter.rows
        log.info("%s: %d lines, %d establishments kept so far", name, counter.rows, len(scan.own))
    for name in plan.get("Socios", ()):
        counter = RowCounter()
        with source.open(name) as path:
            for row in iter_partners(path, roots, counter):
                scan.partners[row.cnpj_basico].append(row)
        scan.file_rows["socios_rows"] += counter.rows
        log.info("%s: %d lines, %d partners kept so far", name, counter.rows, sum(map(len, scan.partners.values())))
    return scan


def _label(lookup: dict[str, str], code: str | None, stats: Counter) -> str | None:
    if not code:
        return None
    label = lookup.get(code)
    if label is None:
        stats["unknown_lookup_codes"] += 1
    return label


def _build_company_fields(cnpj: str, company: CompanyRow, scan: Scan,
                          stats: Counter) -> tuple[dict, EstablishmentRow | None, EstablishmentRow | None]:
    root = cnpj[:8]
    own, hq = scan.own.get(cnpj), scan.headquarters.get(root)
    opening_date = (hq.opening_date if hq and hq.opening_date is not None else None) or (own.opening_date if own else None)
    legal_name = mask_cpf_runs(company.legal_name)
    stats["names_cpf_masked"] += legal_name != company.legal_name
    lookups = scan.lookups
    fields = {
        "cnpj_basico": root,
        "legal_name": legal_name,
        "legal_nature_code": company.legal_nature_code,
        "legal_nature": _label(lookups["natureza"], company.legal_nature_code, stats),
        "share_capital_brl": company.share_capital,
        "company_size_code": company.size_code,
        "company_size": _label(COMPANY_SIZE, company.size_code, stats),
        "is_headquarters": own.is_headquarters if own is not None else None,
        "registration_status_code": own.status_code if own else None,
        "registration_status": _label(REGISTRATION_STATUS, own.status_code if own else None, stats),
        "registration_status_date": own.status_date if own else None,
        "opening_date": opening_date,
        "cnae_main_code": own.cnae_main_code if own else None,
        "cnae_main": _label(lookups["cnae"], own.cnae_main_code if own else None, stats),
        "cnae_secondary_codes": (own.cnae_secondary_codes if own else []) or None,
        "uf": own.uf if own else None,
        "municipality_code": own.municipality_code if own else None,
        "municipality": _label(lookups["municipio"], own.municipality_code if own else None, stats),
    }
    return fields, own, hq


def _build_partner_fields(partner: PartnerRow, lookups: dict[str, dict[str, str]], stats: Counter) -> dict:
    document, rejected = sanitize_partner_document(partner.kind, partner.document)
    stats["partner_documents_rejected"] += rejected
    name = mask_cpf_runs(partner.name)
    stats["names_cpf_masked"] += name != partner.name
    stats[{"natural_person": "partners_natural", "legal_entity": "partners_legal", "foreign": "partners_foreign"}[partner.kind]] += 1
    return {
        "partner_kind": partner.kind,
        "partner_name": name,
        "partner_name_norm": normalize_civil_name(name),
        "partner_document": document,
        "qualification_code": partner.qualification_code,
        "qualification": _label(lookups["qualificacao"], partner.qualification_code, stats),
        "entry_date": partner.entry_date,
    }


def build_rows(universe: list[tuple[int, str]], scan: Scan, *, snapshot: str, partners: bool) -> tuple[list[dict], list[dict], Counter]:
    """(registry rows, partner rows, stats). One registry row per supplier whose root is in Empresas; establishment-level
    fields (status, CNAE, UF, municipality) come from the supplier's own CNPJ while opening_date comes from the head
    office (a branch of an old company must not look new)."""
    stats: Counter = Counter({k: 0 for k in (
        "suppliers_total", "suppliers_without_registry", "branch_suppliers", "registry_without_establishment",
        "names_cpf_masked", "unknown_lookup_codes", "partner_documents_rejected",
        "partners_natural", "partners_legal", "partners_foreign")})
    registry, partner_rows = [], []
    partner_hash = RowHasher(f"{SOURCE}:{snapshot}:Socios")
    for supplier_id, cnpj in universe:
        stats["suppliers_total"] += 1
        root = cnpj[:8]
        company = scan.companies.get(root)
        if company is None:
            stats["suppliers_without_registry"] += 1
            continue
        fields, own, hq = _build_company_fields(cnpj, company, scan, stats)
        stats["branch_suppliers"] += fields["is_headquarters"] is False
        if own is None:
            stats["registry_without_establishment"] += 1
        hq_key = f"\x1e{hq.line_key}" if hq is not None and hq is not own else ""
        registry.append({
            "supplier_id": supplier_id, **fields, "snapshot": snapshot,
            "source_row_hash": row_hash(
                f"{SOURCE}:{snapshot}:registry", f"{cnpj}\x1e{company.line_key}\x1e{own.line_key if own else ''}{hq_key}"),
        })
        if not partners:
            continue
        for partner in scan.partners.get(root, ()):
            pfields = _build_partner_fields(partner, scan.lookups, stats)
            partner_rows.append({
                "supplier_id": supplier_id, **pfields, "snapshot": snapshot,
                "source_row_hash": partner_hash(f"{cnpj}\x1f{partner.line_key}"),
            })
    return registry, partner_rows, stats


def build_extra_payload(extra_cnpjs: Sequence[str], scan: Scan, *, snapshot: str, partners: bool) -> dict:
    """Build the JSON-serializable private local payload for operator-supplied extra CNPJs (no DB writes)."""
    stats: Counter = Counter()
    companies: list[dict] = []
    not_found: list[str] = []
    for cnpj in extra_cnpjs:
        root = cnpj[:8]
        company = scan.companies.get(root)
        if company is None:
            not_found.append(cnpj)
            continue
        fields, _, _ = _build_company_fields(cnpj, company, scan, stats)
        partner_list: list[dict] = []
        if partners:
            for partner in scan.partners.get(root, ()):
                pfields = _build_partner_fields(partner, scan.lookups, stats)
                partner_list.append({
                    **pfields,
                    "entry_date": pfields["entry_date"].isoformat() if pfields["entry_date"] is not None else None,
                })
        companies.append({
            "cnpj": cnpj,
            **fields,
            "share_capital_brl": str(fields["share_capital_brl"]) if fields["share_capital_brl"] is not None else None,
            "registration_status_date": (
                fields["registration_status_date"].isoformat() if fields["registration_status_date"] is not None else None
            ),
            "opening_date": fields["opening_date"].isoformat() if fields["opening_date"] is not None else None,
            "cnae_secondary_codes": list(fields["cnae_secondary_codes"] or []),
            "partners": partner_list,
        })
    return {"snapshot": snapshot, "partners_included": partners, "companies": companies, "not_found": not_found}


# --- the privacy gate -------------------------------------------------------------------------------------------

def assert_no_cpf_runs(conn: Connection, snapshot: str) -> None:
    """Raise PrivacyGateError when a stored text column of this load's scope holds an 11-digit run or a formatted CPF.
    Legal-entity documents are CNPJs (8 or 14 digits) and are exempt; every name and every natural-person or foreign
    document is checked."""
    scope = _scope_sql(snapshot)
    checks = {
        "supplier_registry.legal_name": f"SELECT count(*) FROM supplier_registry WHERE {scope} AND legal_name ~ :run",
        "supplier_partner.partner_name": f"SELECT count(*) FROM supplier_partner WHERE {scope} AND (partner_name ~ :run OR partner_name_norm ~ :run)",
        "supplier_partner.partner_document": (
            f"SELECT count(*) FROM supplier_partner WHERE {scope} AND partner_kind <> 'legal_entity' AND partner_document ~ :run"),
    }
    hits = {name: n for name, sql in checks.items() if (n := conn.execute(text(sql), {"run": _CPF_RUN_SQL}).scalar_one())}
    if hits:
        raise PrivacyGateError(f"CPF-like digit runs in stored columns: {hits}")


def assert_no_cpf_runs_in_extra(payload: dict) -> None:
    """Privacy gate for the private local output file: mirrors assert_no_cpf_runs and the migration-018 partner
    document CHECK constraints so no full CPF or malformed document can ever be written to disk."""
    hits: Counter = Counter()
    for company in payload.get("companies", ()):
        for field in _EXTRA_TEXT_FIELDS:
            val = company.get(field)
            if isinstance(val, str) and _CPF_RUN_RE.search(val):
                hits[f"extra_company.{field}"] += 1
        for partner in company.get("partners", ()):
            kind = partner.get("partner_kind")
            if kind not in _PARTNER_KINDS:
                hits["extra_partner.partner_kind"] += 1
            for field in ("partner_name", "partner_name_norm", "qualification"):
                val = partner.get(field)
                if isinstance(val, str) and _CPF_RUN_RE.search(val):
                    hits[f"extra_partner.{field}"] += 1
            doc = partner.get("partner_document")
            if doc is not None:
                if not isinstance(doc, str):
                    hits["extra_partner.partner_document"] += 1
                elif kind == "legal_entity":
                    if not _LEGAL_DOC_RE.fullmatch(doc):
                        hits["extra_partner.partner_document"] += 1
                else:
                    if _CPF_RUN_RE.search(doc) or not _CPF_MASK_RE.fullmatch(doc):
                        hits["extra_partner.partner_document"] += 1
    if hits:
        raise PrivacyGateError(f"CPF-like digit runs or invalid partner documents in extra output: {dict(hits)}")


def write_extra_output(path: Path, payload: dict) -> None:
    """Validate privacy and atomically write the private JSON output outside the repository with mode 0600."""
    target = _assert_outside_repo(path)
    assert_no_cpf_runs_in_extra(payload)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# --- read-only candidate lookup by company name -----------------------------------------------------------------

@dataclass(frozen=True)
class CompanyCandidate:
    cnpj: str
    legal_name: str
    status: str | None
    municipality: str | None
    uf: str | None
    is_headquarters: bool | None


def _clean_display_text(value: str) -> str:
    return _DISPLAY_WS.sub(" ", value).strip()


def find_candidates(source: ReleaseSource, queries: Sequence[str]) -> list[CompanyCandidate]:
    """Read-only search over Empresas + Estabelecimentos + Municipios for human confirmation. Writes nothing and
    never auto-selects a candidate."""
    if not queries or any(not normalize_civil_name(q) for q in queries):
        raise ValueError("each --find-name query must contain letters or digits")
    plan = plan_find_files(source.names())
    with source.open("Municipios.zip") as path:
        municipios = read_lookup(path)
    companies: dict[str, CompanyRow] = {}
    for name in plan["Empresas"]:
        with source.open(name) as path:
            for row in iter_companies_by_name(path, queries):
                if row.cnpj_basico in companies:
                    raise ReleaseError(f"Empresas lists root {row.cnpj_basico} twice")
                companies[row.cnpj_basico] = row
    if not companies:
        return []
    establishments: dict[str, list[EstablishmentRow]] = defaultdict(list)
    for name in plan["Estabelecimentos"]:
        with source.open(name) as path:
            for est in iter_establishments_for_roots(path, companies):
                establishments[est.cnpj_basico].append(est)
    candidates: list[CompanyCandidate] = []
    for root, company in companies.items():
        legal_name = _clean_display_text(mask_cpf_runs(company.legal_name))
        ests = establishments.get(root)
        if not ests:
            candidates.append(CompanyCandidate(root, legal_name, None, None, None, None))
            continue
        for est in ests:
            status = REGISTRATION_STATUS.get(est.status_code, est.status_code) if est.status_code else None
            municipality = municipios.get(est.municipality_code) if est.municipality_code else None
            candidates.append(CompanyCandidate(est.cnpj, legal_name, status, municipality, est.uf, est.is_headquarters))
    return sorted(candidates, key=lambda c: (c.legal_name, c.cnpj))


def format_candidates(candidates: Sequence[CompanyCandidate]) -> str:
    lines = ["cnpj\tlegal_name\tstatus\tmunicipality\tuf"]
    for c in candidates:
        lines.append("\t".join((c.cnpj, c.legal_name, c.status or "", c.municipality or "", c.uf or "")))
    return "\n".join(lines)


# --- the load -----------------------------------------------------------------------------------------------------

def load_rfb(engine: Engine, source: ReleaseSource, *, snapshot: str, profile: DataProfile,
             folder_last_modified: str | None = None, cnpj_prefix: str | None = None,
             extra_cnpjs: Sequence[str] = (), extra_out: Path | None = None) -> PartitionResult:
    """Steps 2-4 of the module docstring. cnpj_prefix exists so tests can run on sentinel suppliers only. Reading or
    layout problems raise (nothing is written); a failure while writing is logged as an 'error' partition.
    When extra_cnpjs and extra_out are provided, those companies are written only to the private 0600 file at
    extra_out (outside the repository), never to PostgreSQL."""
    normalized_extra, resolved_out = _validate_extra_args(extra_cnpjs, extra_out)
    plan = plan_files(source.names(), partners=profile.enrich_partners)
    universe = supplier_universe(engine, cnpj_prefix)
    scan = scan_release(source, plan, universe, extra_cnpjs=normalized_extra)
    registry, partner_rows, stats = build_rows(universe, scan, snapshot=snapshot, partners=profile.enrich_partners)
    extra_payload = (
        build_extra_payload(normalized_extra, scan, snapshot=snapshot, partners=profile.enrich_partners)
        if normalized_extra else None
    )
    lookup_rows = [{"snapshot": snapshot, "kind": kind, "code": code, "label": label}
                   for kind, codes in sorted(scan.lookups.items()) for code, label in sorted(codes.items()) if label]
    stats.update(scan.file_rows)
    stats["lookup_rows"] = len(lookup_rows)
    if not profile.enrich_partners:
        stats["partners_skipped"] = 1
    stat_values: dict = dict(stats)
    stat_values["folder_last_modified"] = folder_last_modified
    source_sum = sum((r["share_capital_brl"] for r in registry if r["share_capital_brl"] is not None), Decimal("0"))
    staged = StagedPartition(registry, len(registry), source_sum, stat_values)

    def replace_children(conn: Connection) -> None:
        conn.execute(supplier_partner.delete().where(snapshot_scope(supplier_partner.c.snapshot, snapshot)))
        conn.execute(registry_lookup.delete().where(snapshot_scope(registry_lookup.c.snapshot, snapshot)))
        for start in range(0, len(partner_rows), 5000):
            conn.execute(insert(supplier_partner), partner_rows[start:start + 5000])
        for start in range(0, len(lookup_rows), 5000):
            conn.execute(insert(registry_lookup), lookup_rows[start:start + 5000])
        stored = conn.execute(text(f"SELECT count(*) FROM supplier_partner WHERE {_scope_sql(snapshot)}")).scalar_one()
        if stored != len(partner_rows):
            raise ReconciliationError(f"persisted {stored} partners, staged {len(partner_rows)}")
        assert_no_cpf_runs(conn, snapshot)
        if extra_payload is not None:
            assert_no_cpf_runs_in_extra(extra_payload)

    partition = Partition(SOURCE, snapshot, supplier_registry, snapshot_scope(supplier_registry.c.snapshot, snapshot),
                          value_column="share_capital_brl")
    result = replace_partition(engine, partition, lambda conn: staged, after_insert=replace_children,
                               profile=profile.name, allow_empty=not universe)
    if result.ok and extra_payload is not None and resolved_out is not None:
        write_extra_output(resolved_out, extra_payload)
    return result


def load_from_share(engine: Engine, share: RfbShare, client: httpx.Client, *, snapshot: str, profile: DataProfile,
                    cache_dir: Path = DEFAULT_CACHE_DIR, cnpj_prefix: str | None = None,
                    snapshot_prefix: str = "", extra_cnpjs: Sequence[str] = (),
                    extra_out: Path | None = None) -> PartitionResult:
    """The release folder `snapshot` of the share, streamed one ZIP at a time. snapshot_prefix ('TEST-') marks sentinel rows.
    The downloaded ZIPs are kept in the cache (a retry reuses them) and deleted only after the load was written
    successfully; a failed or raising run leaves them."""
    _validate_extra_args(extra_cnpjs, extra_out)
    release = WebDavRelease(client, share, snapshot, cache_dir)
    result = load_rfb(engine, release, snapshot=f"{snapshot_prefix}{snapshot}", profile=profile,
                      folder_last_modified=release.folder_last_modified, cnpj_prefix=cnpj_prefix,
                      extra_cnpjs=extra_cnpjs, extra_out=extra_out)
    if result.ok:
        release.cleanup()
    return result


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load the Receita Federal CNPJ registry and QSA of the suppliers.")
    parser.add_argument("--snapshot", default=None, help="release folder YYYY-MM (default: the newest on the share)")
    parser.add_argument("--profile", default=None, help="data profile (default: DATA_PROFILE or profiles.yaml default)")
    parser.add_argument("--dir", type=Path, default=None, help="use the ZIPs already in this directory instead of downloading")
    parser.add_argument("--extra-cnpj", action="append", default=[],
                        help="additional 14-digit CNPJ to export to --extra-out (repeatable; never written to DB)")
    parser.add_argument("--extra-cnpjs-file", type=Path, default=None,
                        help="local file with additional CNPJs (one per line, # comments allowed; never written to DB)")
    parser.add_argument("--extra-out", type=Path, default=None,
                        help="private local output file path outside the repository (mode 0600) for --extra-cnpj(s)")
    parser.add_argument("--find-name", action="append", default=[],
                        help="read-only lookup of candidate CNPJs by company name (repeatable; writes nothing to DB)")
    args = parser.parse_args(argv)

    if args.snapshot is not None and not _SNAPSHOT.fullmatch(args.snapshot):
        parser.error(f"--snapshot must look like YYYY-MM, got {args.snapshot!r}")

    if args.find_name:
        if args.extra_cnpj or args.extra_cnpjs_file is not None or args.extra_out is not None:
            parser.error("--find-name is read-only and cannot be combined with --extra-*")
        if any(not normalize_civil_name(q) for q in args.find_name):
            parser.error("--find-name query must contain letters or digits")
        if args.dir is not None:
            candidates = find_candidates(LocalRelease(args.dir), args.find_name)
        else:
            client = make_client()
            try:
                share = RfbShare.from_env()
                snapshot = args.snapshot or newest_snapshot(client, share)
                log.info("searching RFB release %s for %d name query(ies)", snapshot, len(args.find_name))
                candidates = find_candidates(WebDavRelease(client, share, snapshot, DEFAULT_CACHE_DIR), args.find_name)
            finally:
                client.close()
        print(format_candidates(candidates))
        return 0

    if args.dir is not None and not args.snapshot:
        parser.error("--dir needs --snapshot YYYY-MM (the folder's month)")

    raw_extra = list(args.extra_cnpj)
    if args.extra_cnpjs_file is not None:
        try:
            file_cnpjs = read_extra_cnpjs_file(args.extra_cnpjs_file)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if not file_cnpjs:
            parser.error(f"--extra-cnpjs-file has no CNPJs: {args.extra_cnpjs_file}")
        raw_extra.extend(file_cnpjs)
    try:
        extra_cnpjs, extra_out = _validate_extra_args(raw_extra, args.extra_out)
    except ValueError as exc:
        parser.error(str(exc))

    profile = get_profile(args.profile)
    engine = make_engine()
    try:
        with advisory_lock(engine, LOCK_NAME):
            if args.dir is not None:
                result = load_rfb(engine, LocalRelease(args.dir), snapshot=args.snapshot, profile=profile,
                                  extra_cnpjs=extra_cnpjs, extra_out=extra_out)
            else:
                client = make_client()
                try:
                    share = RfbShare.from_env()
                    snapshot = args.snapshot or newest_snapshot(client, share)
                    log.info("loading the RFB release %s (profile %s, partners %s)", snapshot, profile.name, profile.enrich_partners)
                    result = load_from_share(engine, share, client, snapshot=snapshot, profile=profile,
                                             extra_cnpjs=extra_cnpjs, extra_out=extra_out)
                finally:
                    client.close()
        log.info("%s %s %s: rows %d/%d, capital sum %s/%s, stats=%s, error=%s", result.source, result.partition_key,
                 result.status, result.persisted_rows, result.source_rows, result.persisted_sum, result.source_sum,
                 result.stats, result.error)
    finally:
        engine.dispose()
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
