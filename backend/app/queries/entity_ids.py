"""Public prefixed entity ids, parsed in one place (ADR-020 §3, ADR-022 §5).

| prefix                     | meaning                                                          |
| -------------------------- | ---------------------------------------------------------------- |
| `deputy_{camara_id}`       | Câmara compatibility alias of a person (the pre-v2 deputy id)    |
| `beneficiary_{cnpj}`       | compatibility alias of the supplier with that CNPJ               |
| `person_{person_id}`       | a person (`person.id`)                                           |
| `author_{author_id}`       | an amendment author (`author.id`); collective or unresolved      |
| `supplier_{supplier_id}`   | a supplier without CNPJ (named airline, CC-2)                    |

Anything else (including the retired `party_`, `state_`, `municipality_`) is invalid.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

EntityKind = Literal["deputy", "beneficiary", "person", "author", "supplier"]

ENTITY_KINDS: frozenset[str] = frozenset({"deputy", "beneficiary", "person", "author", "supplier"})

# Ids are bound as PostgreSQL int4 (asyncpg raises a DataError past int32 -> 500): the parser and
# the routers' `Path(ge=1, le=INT32_MAX)` share this one bound (P3-3 review m1).
INT32_MAX = 2**31 - 1

_INTEGER = re.compile(r"^-?\d{1,19}$")
_CNPJ_CPF = re.compile(r"^\d{11,14}$")


class InvalidEntityId(ValueError):
    """The id does not have a known prefix and a well-formed key."""


@dataclass(frozen=True)
class EntityRef:
    kind: EntityKind
    key: int | str

    @property
    def entity_id(self) -> str:
        return f"{self.kind}_{self.key}"


def parse_entity_id(entity_id: str, allowed: frozenset[str] = ENTITY_KINDS) -> EntityRef:
    prefix, sep, key = entity_id.partition("_")
    if not sep or not key or prefix not in allowed:
        raise InvalidEntityId(f"Invalid entity_id format: {entity_id}")
    if prefix == "beneficiary":
        if not _CNPJ_CPF.match(key):
            raise InvalidEntityId(f"Invalid entity_id format: {entity_id}")
        return EntityRef("beneficiary", key)
    if not _INTEGER.match(key) or not 1 <= int(key) <= INT32_MAX:
        raise InvalidEntityId(f"Invalid entity_id format: {entity_id}")
    return EntityRef(prefix, int(key))  # type: ignore[arg-type]


def person_entity_id(person_id: int) -> str:
    return f"person_{person_id}"


def author_entity_id(author_id: int) -> str:
    return f"author_{author_id}"


def supplier_entity_id(supplier_id: int, cnpj: str | None) -> str:
    """CNPJ suppliers keep the compatibility `beneficiary_{cnpj}` id; others use `supplier_{id}`."""
    return f"beneficiary_{cnpj}" if cnpj else f"supplier_{supplier_id}"
