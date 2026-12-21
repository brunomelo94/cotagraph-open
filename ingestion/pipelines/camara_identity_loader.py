"""Câmara deputies, legislatures 52–57 -> person / person_identity / mandate (ADR-018).

List: /deputados?idLegislatura=N (paginated; repeats an id per status change -> the last
row per (id, legislature) gives party/UF/photo). Detail: /deputados/{id} (civil name, CPF,
birth date, current photo `ultimoStatus.urlFoto`). One Câmara mandate per legislature with the legislature's dates.
Run: python -m pipelines.camara_identity_loader [--legislatures 52 53 ...]
"""
from __future__ import annotations

import argparse
import copy
import logging
import sys
from collections import defaultdict
from typing import Sequence

from sqlalchemy.engine import Engine

from pipelines.cpf_mask import (
    CPF_MASK_HMAC_ENV_VAR, cpf_mask_hash_from_cpf, get_cpf_mask_hmac_key, validate_hmac_key,
)
from pipelines.http_cache import CachedHttp, JsonGetter
from pipelines.identity_resolution import (
    DEFAULT_LEGISLATURES, LEGISLATURE_PERIODS, MandateIn, SourcePerson, write_identity,
)
from pipelines.normalize import cpf_hash, normalize_photo_url, parse_birth_date
from pipelines.partition_load import PartitionResult
from pipelines.v2_read_model import refresh_after_load
from pipelines.v2_schema import make_engine

log = logging.getLogger("camara_identity_loader")
CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
_UNSET = object()


def fetch_legislature_members(http: JsonGetter, legislature: int) -> list[dict]:
    rows: list[dict] = []
    page = 1
    while True:
        payload = http.get_json(f"{CAMARA_API}/deputados", {
            "idLegislatura": legislature, "itens": 100, "pagina": page, "ordem": "ASC", "ordenarPor": "id"})
        rows.extend(payload.get("dados") or [])
        if not any(link.get("rel") == "next" for link in payload.get("links") or []):
            return rows
        page += 1


def _extract_civil_name(detail: dict) -> str:
    status = detail.get("ultimoStatus") or {}
    return (detail.get("nomeCivil") or status.get("nome") or "").strip()


def redact_deputy_detail(data: dict, *, hmac_key: bytes | str | None = None) -> dict:
    """Return a copy of the detail payload with the raw CPF replaced by its hashes (never cached).

    Always removes raw `cpf` before anything reaches disk cache or memory consumers. When
    `hmac_key` is provided, also computes the keyed `cpf_mask_hash` (ADR-032) from positions 4-9
    and the deputy's normalised civil name.
    """
    key_bytes = validate_hmac_key(hmac_key) if hmac_key is not None else None
    redacted = copy.deepcopy(data)
    dados = redacted.get("dados") or {}
    cpf = dados.pop("cpf", None)
    if cpf:
        dados["cpf_hash"] = cpf_hash(cpf)
        if key_bytes is not None:
            mask_hash = cpf_mask_hash_from_cpf(cpf, _extract_civil_name(dados), key_bytes)
            if mask_hash:
                dados["cpf_mask_hash"] = mask_hash
            else:
                dados.pop("cpf_mask_hash", None)
    if key_bytes is None:
        dados.pop("cpf_mask_hash", None)
    return redacted


def fetch_deputy_detail(
    http: JsonGetter,
    camara_id: int,
    *,
    hmac_key: bytes | str | None = None,
    use_cache: bool = True,
    refresh_cache: bool = False,
) -> dict:
    return http.get_json(
        f"{CAMARA_API}/deputados/{camara_id}",
        use_cache=use_cache,
        refresh_cache=refresh_cache,
        redact=lambda payload: redact_deputy_detail(payload, hmac_key=hmac_key),
    )["dados"]


def build_people(members_by_leg: dict[int, list[dict]], details: dict[int, dict]) -> list[SourcePerson]:
    last_row: dict[tuple[int, int], dict] = {}
    for legislature, rows in members_by_leg.items():
        for row in rows:
            last_row[(int(row["id"]), legislature)] = row
    mandates: dict[int, list[MandateIn]] = defaultdict(list)
    for (camara_id, legislature), row in sorted(last_row.items()):
        start, end = LEGISLATURE_PERIODS[legislature]
        mandates[camara_id].append(MandateIn(
            "camara", str(camara_id), legislature, start, end,
            (row.get("siglaPartido") or "").strip() or None, (row.get("siglaUf") or "").strip() or None,
            display_name=(row.get("nome") or "").strip() or None))
    # The list row of the latest legislature is the fallback when the detail has no photo.
    list_photo: dict[int, str | None] = {}
    for (camara_id, _legislature), row in sorted(last_row.items(), key=lambda kv: kv[0][1]):
        list_photo[camara_id] = normalize_photo_url(row.get("urlFoto")) or list_photo.get(camara_id)
    people = []
    for camara_id in sorted(mandates):
        detail = details[camara_id]
        status = detail.get("ultimoStatus") or {}
        civil = _extract_civil_name(detail)
        display = (status.get("nomeEleitoral") or status.get("nome") or civil).strip()
        birth_date = parse_birth_date(detail.get("dataNascimento"))
        people.append(SourcePerson(
            "camara", str(camara_id), civil, display, birth_date,
            detail.get("cpf_hash"), tuple(mandates[camara_id]),
            normalize_photo_url(status.get("urlFoto")) or list_photo.get(camara_id),
            cpf_mask_hash=detail.get("cpf_mask_hash")))
    return people


def load_camara_identity(
    engine: Engine,
    http: JsonGetter,
    legislatures: Sequence[int] = DEFAULT_LEGISLATURES,
    *,
    partition_key: str | None = None,
    hmac_key: bytes | str | None | object = _UNSET,
    refresh_cpf_mask: bool = False,
) -> PartitionResult:
    resolved_key = (
        get_cpf_mask_hmac_key()
        if hmac_key is _UNSET
        else (validate_hmac_key(hmac_key) if hmac_key is not None else None)
    )
    if refresh_cpf_mask and resolved_key is None:
        raise ValueError(f"{CPF_MASK_HMAC_ENV_VAR} must be set when refresh_cpf_mask=True")
    members = {legislature: fetch_legislature_members(http, legislature) for legislature in legislatures}
    ids = sorted({int(row["id"]) for rows in members.values() for row in rows})
    log.info("Câmara: %d distinct deputies in legislatures %s", len(ids), list(legislatures))
    details = {
        camara_id: fetch_deputy_detail(
            http,
            camara_id,
            hmac_key=resolved_key,
            use_cache=True,
            refresh_cache=refresh_cpf_mask,
        )
        for camara_id in ids
    }
    people = build_people(members, details)
    cpf_mask_hashes = sum(1 for p in people if p.cpf_mask_hash)
    missing_in_cache = sum(1 for p in people if resolved_key is not None and p.cpf_hash and not p.cpf_mask_hash)
    if missing_in_cache:
        log.warning(
            "Câmara: %d cached deputies lack cpf_mask_hash; re-run with --refresh-cpf-mask to backfill",
            missing_in_cache,
        )
    key = partition_key or f"leg{min(legislatures)}-{max(legislatures)}"
    return write_identity(
        engine, "camara_identity", key, people,
        extra_stats={
            "cpf_mask_hashes": cpf_mask_hashes,
            "cpf_mask_hash_missing_in_cache": missing_in_cache,
        },
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load Câmara identities (person/mandate, ADR-018, ADR-032).")
    parser.add_argument("--legislatures", nargs="+", type=int, default=list(DEFAULT_LEGISLATURES))
    parser.add_argument(
        "--refresh-cpf-mask",
        action="store_true",
        help="Bypass the HTTP detail cache to backfill or rotate person.cpf_mask_hash (requires CPF_MASK_HMAC_KEY).",
    )
    args = parser.parse_args(argv)
    hmac_key = get_cpf_mask_hmac_key()
    if args.refresh_cpf_mask and hmac_key is None:
        log.error("%s must be set when using --refresh-cpf-mask", CPF_MASK_HMAC_ENV_VAR)
        return 1
    engine = make_engine()
    try:
        result = load_camara_identity(
            engine, CachedHttp(), tuple(args.legislatures),
            hmac_key=hmac_key, refresh_cpf_mask=args.refresh_cpf_mask,
        )
        refreshed = refresh_after_load(engine) if result.ok else False
    finally:
        engine.dispose()
    log.info("camara_identity %s: %d/%d identities, stats=%s, error=%s",
             result.status, result.persisted_rows, result.source_rows, result.stats, result.error)
    return 0 if result.ok and refreshed else 1


if __name__ == "__main__":
    sys.exit(main())
