"""One read source (ADR-022 §1, P3-7): the legacy read path and the DATA_READ_SOURCE switch are gone, so
every route reads v2; routers carry no SQL/Cypher (ADR-020 §1); entity ids are parsed in one place."""
import ast
import pathlib

import pytest

from app.config import Settings
from app.queries.entity_ids import (
    ENTITY_KINDS,
    EntityRef,
    InvalidEntityId,
    parse_entity_id,
    supplier_entity_id,
)

# Routes that answered 404 under the retired `legacy` read source; they always answer now.
FORMERLY_V2_ONLY = ["/api/v1/people", "/api/v1/meta/data-profile"]


def test_there_is_no_read_source_switch(monkeypatch):
    """An old .env line `DATA_READ_SOURCE=legacy` is ignored: there is nothing left to switch to."""
    assert "data_read_source" not in Settings.model_fields
    monkeypatch.setenv("DATA_READ_SOURCE", "legacy")
    assert not hasattr(Settings(_env_file=None), "data_read_source")


@pytest.mark.parametrize("path", FORMERLY_V2_ONLY)
async def test_formerly_v2_only_routes_always_answer(v2_client, path):
    assert (await v2_client.get(path)).status_code == 200


async def test_v2_deputies_are_the_parlamentares_list_with_compat_keys(v2_client, v2_world):
    response = await v2_client.get("/api/v1/deputies", params={"state": "ES", "party": "NOVO"})
    assert response.status_code == 200
    items = {i["person_id"]: i for i in response.json()["items"]}
    sen = items[v2_world.persons["sen"]]
    assert sen["state"] == sen["uf"] == "ES" and sen["role"] == "senator" and sen["camara_id"] is None


async def test_health_no_longer_reports_a_read_source(client):
    body = (await client.get("/health")).json()
    assert "read_source" not in body


def test_routers_contain_no_sql_or_cypher():
    """Architecture rule (ADR-020 §1): routers are HTTP-only adapters.

    Routers must not import SQLAlchemy query constructs (select, text, insert,
    update, delete, func) or the Neo4j driver, nor call .execute()/.run() on a
    session or driver object. Query logic belongs in app.queries.
    """
    routers = pathlib.Path(__file__).resolve().parents[1] / "app" / "routers"
    forbidden_sql = {"select", "text", "insert", "update", "delete", "func"}
    offenders: dict[str, list[str]] = {}

    for path in sorted(routers.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        violations: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "neo4j" or alias.name.startswith("neo4j."):
                        violations.append(f"import {alias.name}")
                    elif alias.name.startswith("sqlalchemy") and alias.name.split(".")[-1] in forbidden_sql:
                        violations.append(f"import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "neo4j" or mod.startswith("neo4j."):
                    violations.append(f"from {mod} import ...")
                elif mod == "sqlalchemy" or mod.startswith("sqlalchemy."):
                    for alias in node.names:
                        if alias.name in forbidden_sql:
                            violations.append(f"from {mod} import {alias.name}")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr in {"execute", "run"}:
                    violations.append(f"call to .{node.func.attr}() (line {node.lineno})")
        if violations:
            offenders[path.name] = violations

    assert offenders == {}


def test_entity_id_parsing():
    assert parse_entity_id("deputy_204554") == EntityRef("deputy", 204554)
    assert parse_entity_id("person_7") == EntityRef("person", 7)
    assert parse_entity_id("author_12").entity_id == "author_12"
    assert parse_entity_id("beneficiary_07319323000191") == EntityRef("beneficiary", "07319323000191")
    assert parse_entity_id("supplier_3") == EntityRef("supplier", 3)
    for bad in ("party_PT", "state_SP", "municipality_1", "person_abc", "deputy_", "beneficiary_ABC", "nounderscore"):
        with pytest.raises(InvalidEntityId):
            parse_entity_id(bad)
    assert ENTITY_KINDS == {"deputy", "beneficiary", "person", "author", "supplier"}
    assert supplier_entity_id(5, "07319323000191") == "beneficiary_07319323000191"
    assert supplier_entity_id(5, None) == "supplier_5"
