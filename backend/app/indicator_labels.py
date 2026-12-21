"""pt-BR labels of the enum values the indicator downloads show (CSV cells and the LEIA-ME text).

One mapping table per enum, the single backend home of "what we call it in Portuguese". They are the same
strings as `frontend/src/lib/labels.ts` (`legalNatureGroupLabel`, `AMENDMENT_TYPE_LABELS`,
`AUTHOR_KIND_FILTER_LABELS`, `houseShortLabel`, `PAYMENT_PATH_LABELS`), so a downloaded file reads like the page it came from.
An unknown code is returned unchanged (never lost).
"""
from __future__ import annotations

LEGAL_NATURE_GROUP_LABELS = {
    "for_profit": "Empresas (fins lucrativos)",
    "nonprofit": "Entidades sem fins lucrativos",
    "public": "Entes públicos",
    "unknown": "Outras naturezas ou não informada",
}

AUTHOR_KIND_LABELS = {
    "person": "Parlamentar",
    "bancada": "Bancada estadual",
    "comissao": "Comissão",
    "relator": "Relator-geral",
}

HOUSE_LABELS = {
    "camara": "Câmara",
    "senado": "Senado",
}

AMENDMENT_TYPE_LABELS = {
    "finalidade_definida": "Individual · Finalidade definida",
    "transferencia_especial": "Individual · Transferência especial",
    "bancada": "Bancada",
    "comissao": "Comissão",
    "relator": "Relator",
}

EVIDENCE_KIND_LABELS = {
    "amendment": "Emenda parlamentar",
    "quota": "Cota parlamentar",
}

# `dirigente_comum` (ADR-031): how the money reached an entity. A convênio means an amendment of the
# parliamentarian names the entity as convenente; a direct payment is a federal body paying its own supplier.
PAYMENT_PATH_LABELS = {
    "convenio": "Convênio",
    "direto": "Pagamento direto",
    "misto": "Convênio e pagamento direto",
}


def _label(table: dict[str, str], code: str | None) -> str:
    return "" if code is None else table.get(code, code)


def legal_nature_group(code: str | None) -> str:
    return _label(LEGAL_NATURE_GROUP_LABELS, code)


def author_kind(code: str | None) -> str:
    return _label(AUTHOR_KIND_LABELS, code)


def house(code: str | None) -> str:
    return _label(HOUSE_LABELS, code)


def amendment_type(code: str | None) -> str:
    return _label(AMENDMENT_TYPE_LABELS, code)


def evidence_kind(code: str | None) -> str:
    return _label(EVIDENCE_KIND_LABELS, code)


def payment_path(code: str | None) -> str:
    return _label(PAYMENT_PATH_LABELS, code)
