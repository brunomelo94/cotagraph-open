"""Deep links to the official portals: the one home of every external URL builder (ADR-023 §5-§6).

Pure functions, no I/O. Routers and other query modules never concatenate these URLs themselves.
The links are for humans: the Portal da Transparência answers 405 to non-browser clients and sits
behind a human check, so Cotagraph never fetches, proxies or scrapes them (tests assert strings).

A builder returns None when its key is not a well-formed identifier (a guessed URL is worse than no
link): a synthetic `SI-…` amendment code has no portal page, and a convênio number that is not purely
numeric (298 of the 81,700 CGU numbers, e.g. `1AAQKR`) is not a SICONV sequential id.

Patterns: the convênio page is verified in a real browser (2026-11-10, journalism plan §3.3); the
TransfereGov link is the exact one the Portal's convênio page offers; the emenda and pessoa-jurídica
patterns are *unconfirmed by automation* (human-check challenge) and are confirmed by hand in PR A4 —
a wrong pattern is a one-line fix here.
"""
from __future__ import annotations

import re

PORTAL_HOST = "portaldatransparencia.gov.br"
TRANSFEREGOV_HOST = "discricionarias.transferegov.sistema.gov.br"

# The only hosts a link of this module may point to; the frontend allow-list (PR A4) mirrors it.
ALLOWED_HOSTS = frozenset({PORTAL_HOST, TRANSFEREGOV_HOST})

_CONVENIO_NUMBER = re.compile(r"^\d{1,12}$")
_SIOP_CODE = re.compile(r"^\d{12}$")
_CNPJ = re.compile(r"^\d{14}$")


def portal_convenio_url(convenio_number: str) -> str | None:
    """Portal da Transparência "Detalhamento de Convênio/Acordo" page (it links on to TransfereGov)."""
    if not _CONVENIO_NUMBER.match(convenio_number):
        return None
    return f"https://{PORTAL_HOST}/convenios/{convenio_number}"


def transferegov_convenio_url(convenio_number: str) -> str | None:
    """TransfereGov (SICONV) convênio page; the public guest login is part of the official link."""
    if not _CONVENIO_NUMBER.match(convenio_number):
        return None
    return (
        f"https://{TRANSFEREGOV_HOST}/voluntarias/ConsultarProposta/"
        f"ResultadoDaConsultaDeConvenioSelecionarConvenio.do?sequencialConvenio={convenio_number}"
        "&Usr=guest&Pwd=guest"
    )


def portal_amendment_url(amendment_code: str) -> str | None:
    """Portal da Transparência page of one emenda; only real 12-digit SIOP codes (not `SI-…`)."""
    if not _SIOP_CODE.match(amendment_code):
        return None
    return f"https://{PORTAL_HOST}/emendas/detalhe?codigoEmenda={amendment_code}"


def portal_legal_entity_url(cnpj: str | None) -> str | None:
    """Portal da Transparência pessoa-jurídica page of a supplier with a CNPJ."""
    if cnpj is None or not _CNPJ.match(cnpj):
        return None
    return f"https://{PORTAL_HOST}/pessoa-juridica/{cnpj}"
