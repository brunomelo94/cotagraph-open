"""Senado senators, legislatures 52–57 -> person / person_identity / mandate (ADR-018).

Lists include suplentes who never took office: only mandates with at least one Exercicio
(and still running on/after 2003-02-01) are kept; a code with none is skipped. No CPF in
this source: matching to Câmara people is by civil name + birth date (identity_resolution).
Run: python -m pipelines.senado_identity_loader [--legislatures 52 53 ...]
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from typing import Sequence

from sqlalchemy.engine import Engine

from pipelines.http_cache import CachedHttp, JsonGetter
from pipelines.identity_resolution import DEFAULT_LEGISLATURES, MandateIn, SourcePerson, write_identity
from pipelines.normalize import normalize_photo_url, parse_birth_date, parse_mandate_date
from pipelines.partition_load import PartitionResult
from pipelines.v2_read_model import refresh_after_load
from pipelines.v2_schema import make_engine

log = logging.getLogger("senado_identity_loader")
SENADO_API = "https://legis.senado.leg.br/dadosabertos"
WINDOW_START = date(2003, 2, 1)


def as_list(value: object) -> list:
    """The Senado JSON (converted from XML) gives a single object instead of a 1-item list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def fetch_legislature_codes(http: JsonGetter, legislature: int) -> list[str]:
    payload = http.get_json(f"{SENADO_API}/senador/lista/legislatura/{legislature}")
    parlamentares = ((payload.get("ListaParlamentarLegislatura") or {}).get("Parlamentares") or {})
    return [str(p["IdentificacaoParlamentar"]["CodigoParlamentar"]) for p in as_list(parlamentares.get("Parlamentar"))]


def fetch_senator(http: JsonGetter, code: str) -> dict:
    return http.get_json(f"{SENADO_API}/senador/{code}")["DetalheParlamentar"]["Parlamentar"]


def fetch_senator_mandates(http: JsonGetter, code: str) -> list[dict]:
    parlamentar = http.get_json(f"{SENADO_API}/senador/{code}/mandatos")["MandatoParlamentar"]["Parlamentar"]
    return as_list((parlamentar.get("Mandatos") or {}).get("Mandato"))


def build_mandate(code: str, raw: dict, display_name: str | None = None) -> MandateIn | None:
    exercicios = as_list((raw.get("Exercicios") or {}).get("Exercicio"))
    if not exercicios:
        return None
    starts = [d for d in (parse_mandate_date(e.get("DataInicio")) for e in exercicios) if d]
    ends = [parse_mandate_date(e.get("DataFim")) for e in exercicios]
    end = None if any(e is None for e in ends) else max(ends)
    if end is not None and end < WINDOW_START:
        return None
    partidos = as_list((raw.get("Partidos") or {}).get("Partido"))
    party = max(partidos, key=lambda p: p.get("DataFiliacao") or "").get("Sigla") if partidos else None
    legislature = int(raw["PrimeiraLegislaturaDoMandato"]["NumeroLegislatura"])
    return MandateIn("senado", code, legislature, min(starts) if starts else None, end, party,
                     raw.get("UfParlamentar") or None, str(raw.get("CodigoMandato") or "") or None,
                     display_name=display_name)


def build_person(code: str, detail: dict, mandates_raw: list[dict]) -> SourcePerson | None:
    ident = detail.get("IdentificacaoParlamentar") or {}
    name = (ident.get("NomeParlamentar") or "").strip() or None
    mandates = tuple(m for m in (build_mandate(code, raw, name) for raw in mandates_raw) if m is not None)
    if not mandates:
        return None
    basic = detail.get("DadosBasicosParlamentar") or {}
    civil = (ident.get("NomeCompletoParlamentar") or ident.get("NomeParlamentar") or "").strip()
    display = (ident.get("NomeParlamentar") or civil).strip()

    birth_date = parse_birth_date(basic.get("DataNascimento"))

    return SourcePerson("senado", code, civil, display, birth_date, None, mandates,
                        normalize_photo_url(ident.get("UrlFotoParlamentar")))


def load_senado_identity(engine: Engine, http: JsonGetter, legislatures: Sequence[int] = DEFAULT_LEGISLATURES,
                         *, partition_key: str | None = None) -> PartitionResult:
    codes = sorted({code for legislature in legislatures for code in fetch_legislature_codes(http, legislature)})
    log.info("Senado: %d distinct codes in legislatures %s", len(codes), list(legislatures))
    people = []
    for code in codes:
        person = build_person(code, fetch_senator(http, code), fetch_senator_mandates(http, code))
        if person is not None:
            people.append(person)
    key = partition_key or f"leg{min(legislatures)}-{max(legislatures)}"
    return write_identity(engine, "senado_identity", key, people, extra_stats={
        "codes_listed": len(codes), "skipped_never_exercised": len(codes) - len(people)})


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Load Senado identities (person/mandate, ADR-018).")
    parser.add_argument("--legislatures", nargs="+", type=int, default=list(DEFAULT_LEGISLATURES))
    args = parser.parse_args(argv)
    engine = make_engine()
    try:
        result = load_senado_identity(engine, CachedHttp(), tuple(args.legislatures))
        refreshed = refresh_after_load(engine) if result.ok else False
    finally:
        engine.dispose()
    log.info("senado_identity %s: %d/%d identities, stats=%s, error=%s",
             result.status, result.persisted_rows, result.source_rows, result.stats, result.error)
    return 0 if result.ok and refreshed else 1


if __name__ == "__main__":
    sys.exit(main())
