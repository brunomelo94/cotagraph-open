"""Graph projection reads on the v2 namespace (ADR-013, ADR-015, ADR-022 §3–5).

The v2 graph (`pipelines/v2_graph_loader.py`) has `:Person`, `:CollectiveAuthor` and
`:Beneficiary:Supplier` nodes and one pair-aggregate `[:SENT_AMENDMENT]` / `[:PAID_VIA_QUOTA]`
relationship per endpoint pair. (The pre-v2 deputy graph -- Deputy nodes and Beneficiary nodes keyed by
`cnpj_cpf` -- was removed in P3-7 by `pipelines/retire_legacy_graph.py`.)

Public node ids: `person_{person_id}`, `author_{author_id}`, `beneficiary_{cnpj}` (CNPJ suppliers,
compatibility) or `supplier_{supplier_id}` (named airlines without CNPJ). `deputy_{camara_id}` and
an `author_{id}` of a person author are accepted as centres and resolve to the person's node; the
response `center` is always the canonical id of the node found.
"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.queries import authors, people
from app.queries.entity_ids import EntityRef, author_entity_id, person_entity_id, supplier_entity_id
from app.queries.errors import NotFound

EdgeType = Literal["amendment", "quota", "all"]
SpenderScope = Literal["people", "all"]


class TopSpender(BaseModel):
    graph_id: str
    node_type: Literal["person", "collective_author"]
    person_id: int | None
    author_id: int | None
    camara_id: int | None
    name: str
    role: str | None
    kind: str | None                  # collective author kind
    party: str | None
    state: str                        # legacy field: the current mandate UF ('' when none)
    uf: str | None
    photo_url: str | None = None      # a person's official photo (ADR-025); null for collective authors
    total_brl: float


class TopSpenders(BaseModel):
    items: list[TopSpender]


class GraphElement(BaseModel):
    data: dict


class ExpandResponse(BaseModel):
    center: str
    nodes: list[GraphElement]
    edges: list[GraphElement]
    truncated: bool
    total_neighbours: int


# --- node mapping ------------------------------------------------------------------------------

def node_id(node) -> str:
    props = dict(node)
    if "Person" in node.labels:
        return person_entity_id(props["person_id"])
    if "CollectiveAuthor" in node.labels:
        return author_entity_id(props["author_id"])
    if "Supplier" in node.labels:
        return supplier_entity_id(props["supplier_id"], props.get("cnpj"))
    raise ValueError(f"not a v2 graph node: {list(node.labels)}")


def node_data(node, photos: dict[int, str] | None = None) -> dict:
    """The node as a Cytoscape element. A person node also carries `photo_url` (from PostgreSQL, ADR-025:
    the projection holds no photo, so the URL can change without rebuilding the graph)."""
    props = dict(node)
    nid = node_id(node)
    if "Person" in node.labels:
        node_type = "person"
        extra = {"role": people.ROLE_BY_HOUSE.get(props.get("house")),
                 "photo_url": (photos or {}).get(props["person_id"])}
    elif "CollectiveAuthor" in node.labels:
        node_type, extra = "collective_author", {"pending_identification": props.get("kind") == "person_unresolved"}
    else:  # Supplier keeps the frontend's "beneficiary" type and the compatibility cnpj_cpf response key
        node_type, extra = "beneficiary", {"cnpj_cpf": props.get("cnpj")}
    return {"id": nid, "label": props.get("name", ""), "type": node_type, **props, **extra}


def _edge_data(rel_type: str, props: dict, source: str, target: str) -> dict:
    data = {
        "id": f"{rel_type}_{source}_{target}",
        "source": source,
        "target": target,
        "type": rel_type.lower(),
        "value_brl": float(props.get("value_brl", 0.0)),
        "years": list(props.get("years") or []),
    }
    if rel_type == "SENT_AMENDMENT":
        data["edge_count"] = int(props.get("edge_count", 0))
        data["types"] = list(props.get("types") or [])
        data["by_type"] = json.loads(props["by_type"]) if props.get("by_type") else {}
    else:
        data["edge_count"] = int(props.get("expense_count", 0))
        data["houses"] = list(props.get("houses") or [])
        data["camara_brl"] = float(props.get("camara_brl", 0.0))
        data["senado_brl"] = float(props.get("senado_brl", 0.0))
    return data


# --- centre resolution -------------------------------------------------------------------------

async def _centre(session: AsyncSession, ref: EntityRef) -> tuple[str, str, int | str]:
    """(label, key property, key value) of the v2 node an entity id designates."""
    if ref.kind == "person":
        return "Person", "person_id", ref.key
    if ref.kind == "deputy":
        return "Person", "person_id", await people.resolve_camara_id(session, int(ref.key))
    if ref.kind == "author":
        person_id = await authors.person_of_author(session, int(ref.key))
        if person_id is not None:
            return "Person", "person_id", person_id
        return "CollectiveAuthor", "author_id", ref.key
    if ref.kind == "beneficiary":
        return "Supplier", "cnpj", ref.key
    return "Supplier", "supplier_id", ref.key


_REL_TYPES = {"amendment": "SENT_AMENDMENT", "quota": "PAID_VIA_QUOTA", "all": "SENT_AMENDMENT|PAID_VIA_QUOTA"}


async def expand(
    session: AsyncSession,
    neo4j,
    ref: EntityRef,
    *,
    limit: int,
    edge_type: EdgeType,
    max_payers: int | None,
) -> ExpandResponse:
    """One hop from a centre, ranked by neighbour value (then id), capped at `limit` neighbours.

    v2 relationships are already one per endpoint pair, so a neighbour contributes at most one
    amendment edge and one quota edge; `nodes <= limit + 1`, `edges <= 2 * limit`.
    """
    label, prop, value = await _centre(session, ref)
    hub_clause = ""
    if max_payers is not None:
        hub_clause = "WHERE NOT other:Supplier OR coalesce(other.payer_count, 0) <= $max_payers"
    query = f"""
        MATCH (center:{label} {{{prop}: $value}})
        OPTIONAL MATCH (center)-[r:{_REL_TYPES[edge_type]}]-(other)
        {hub_clause}
        RETURN center,
               collect(CASE WHEN other IS NULL THEN NULL
                            ELSE {{rel_type: type(r), props: properties(r), other: other}} END) AS found
    """
    record = await (await neo4j.run(query, value=value, max_payers=max_payers)).single()
    if record is None:
        raise NotFound(f"Entity {ref.entity_id} not found")
    center = record["center"]
    center_id = node_id(center)
    center_is_supplier = "Supplier" in center.labels

    neighbours: dict[str, object] = {}
    value_by_neighbour: dict[str, float] = {}
    edges_by_neighbour: dict[str, list[dict]] = {}
    for item in record["found"]:
        other = item["other"]
        other_id = node_id(other)
        source, target = (other_id, center_id) if center_is_supplier else (center_id, other_id)
        neighbours[other_id] = other
        value_by_neighbour[other_id] = round(
            value_by_neighbour.get(other_id, 0.0) + float(item["props"].get("value_brl", 0.0)), 2)
        edges_by_neighbour.setdefault(other_id, []).append(_edge_data(item["rel_type"], item["props"], source, target))

    ranked = sorted(neighbours, key=lambda nid: (-value_by_neighbour[nid], nid))[:limit]
    edges = [e for nid in ranked for e in edges_by_neighbour[nid]]
    edges.sort(key=lambda e: (-e["value_brl"], e["id"]))
    shown = [center] + [neighbours[n] for n in ranked]
    photos = await people.photo_urls(session, [dict(n)["person_id"] for n in shown if "Person" in n.labels])
    nodes = [GraphElement(data=node_data(n, photos)) for n in shown]
    return ExpandResponse(
        center=center_id,
        nodes=nodes,
        edges=[GraphElement(data=e) for e in edges],
        truncated=len(neighbours) > limit,
        total_neighbours=len(neighbours),
    )


# --- top spenders ------------------------------------------------------------------------------

_TOP_ALL_YEARS = """
    MATCH (n)-[r:SENT_AMENDMENT]->(:Supplier)
    WHERE n:Person OR ($scope = 'all' AND n:CollectiveAuthor)
    WITH n, sum(r.value_brl) AS total_brl
    RETURN n, total_brl
    ORDER BY total_brl DESC, coalesce(n.person_id, -1), coalesce(n.author_id, -1)
    LIMIT $limit
"""

# Pair edges carry no per-year value, so one payment year is ranked from the PostgreSQL facts the
# projection is built from, restricted to the pairs the graph actually holds for that year. The
# graph profile's pair rule (e.g. `free_tier`: pair total >= R$ 1 M or Especiais) lives only in the
# projection, so the pairs are read from Neo4j (`_YEAR_PAIRS`) instead of re-implementing the rule:
# the year view then never counts a pair the graph and its expand do not show, and the years of a
# node add up to its all-years total (P3-5 m3).
_YEAR_PAIRS = """
    MATCH (n)-[r:SENT_AMENDMENT]->(s:Supplier)
    WHERE $year IN r.years AND (n:Person OR ($scope = 'all' AND n:CollectiveAuthor))
    RETURN n.person_id AS person_id, n.author_id AS author_id, s.supplier_id AS supplier_id
"""

# The graph node of a payment's author: 'p' + person id for person authors, 'a' + author id otherwise.
_TOP_ONE_YEAR = text(f"""
    WITH pairs AS (
        SELECT DISTINCT p.node_kind, p.node_id, p.supplier_id
        FROM unnest(CAST(:node_kinds AS text[]), CAST(:node_ids AS integer[]), CAST(:supplier_ids AS integer[]))
             AS p(node_kind, node_id, supplier_id)
    ),
    paid AS (
        SELECT au.person_id, CASE WHEN au.person_id IS NULL THEN au.id END AS author_id, sum(ap.value_brl) AS total_brl
        FROM amendment_payment ap
        JOIN amendment a ON a.id = ap.amendment_id
        JOIN author au ON au.id = a.author_id
        JOIN pairs pr ON pr.supplier_id = ap.beneficiary_supplier_id
                     AND pr.node_kind = CASE WHEN au.person_id IS NULL THEN 'a' ELSE 'p' END
                     AND pr.node_id = coalesce(au.person_id, au.id)
        WHERE ap.payment_month >= make_date(:year, 1, 1) AND ap.payment_month < make_date(:year + 1, 1, 1)
        GROUP BY 1, 2
    )
    SELECT paid.*, coalesce(c.display_name, au.display_name) AS name, c.house, c.party,
           coalesce(c.uf, au.uf) AS uf, au.kind,
           CASE WHEN paid.person_id IS NOT NULL THEN {people.camara_id_sql('paid.person_id')} END AS camara_id,
           CASE WHEN paid.person_id IS NOT NULL THEN {people.photo_url_sql('paid.person_id', 'c.house')} END AS photo_url
    FROM paid
    LEFT JOIN person_current_mandate c ON c.person_id = paid.person_id
    LEFT JOIN author au ON au.id = paid.author_id
    ORDER BY paid.total_brl DESC, coalesce(paid.person_id, -1), coalesce(paid.author_id, -1)
    LIMIT :limit
""")


async def top_spenders(
    session: AsyncSession, neo4j, *, year: int | None, limit: int, scope: SpenderScope = "people"
) -> TopSpenders:
    """Amendment money ranking of graph payers: people only (the legacy deputies leaderboard's
    meaning, now with senators) or, with scope=all, collective and unresolved authors too."""
    if year is None:
        records = await (await neo4j.run(_TOP_ALL_YEARS, limit=limit, scope=scope)).data()
        photos = await people.photo_urls(
            session, [rec["n"]["person_id"] for rec in records if "person_id" in rec["n"]])
        items = []
        for rec in records:
            n = rec["n"]
            is_person = "person_id" in n
            items.append(TopSpender(
                graph_id=person_entity_id(n["person_id"]) if is_person else author_entity_id(n["author_id"]),
                node_type="person" if is_person else "collective_author",
                person_id=n.get("person_id"),
                author_id=None if is_person else n.get("author_id"),
                camara_id=n.get("camara_id"),
                name=n.get("name", ""),
                role=people.ROLE_BY_HOUSE.get(n.get("house")) if is_person else None,
                kind=None if is_person else n.get("kind"),
                party=n.get("party"),
                state=n.get("uf") or "",
                uf=n.get("uf"),
                photo_url=photos.get(n["person_id"]) if is_person else None,
                total_brl=round(float(rec["total_brl"]), 2),  # float sum of pair aggregates
            ))
        return TopSpenders(items=items)
    pairs = await (await neo4j.run(_YEAR_PAIRS, year=year, scope=scope)).data()
    if not pairs:
        return TopSpenders(items=[])
    node_kinds = ["p" if p["person_id"] is not None else "a" for p in pairs]
    node_ids = [p["person_id"] if p["person_id"] is not None else p["author_id"] for p in pairs]
    rows = (await session.execute(_TOP_ONE_YEAR, {
        "year": year, "limit": limit, "node_kinds": node_kinds, "node_ids": node_ids,
        "supplier_ids": [p["supplier_id"] for p in pairs],
    })).all()
    return TopSpenders(items=[
        TopSpender(
            graph_id=person_entity_id(r.person_id) if r.person_id is not None else author_entity_id(r.author_id),
            node_type="person" if r.person_id is not None else "collective_author",
            person_id=r.person_id,
            author_id=r.author_id,
            camara_id=r.camara_id,
            name=r.name,
            role=people.ROLE_BY_HOUSE.get(r.house) if r.person_id is not None else None,
            kind=None if r.person_id is not None else r.kind,
            party=r.party,
            state=r.uf or "",
            uf=r.uf,
            photo_url=r.photo_url,
            total_brl=float(r.total_brl),
        )
        for r in rows
    ])
