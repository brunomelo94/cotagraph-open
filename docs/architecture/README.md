---
updated: 2026-12-30
---

# Cotagraph architecture in ten minutes

For someone reading this repository for the first time. It covers what the system does, the five decisions most
worth discussing, and which files to open. Everything else is in the [decision index](adr/README.md) and in
[`system_overview.md`](system_overview.md).

## The problem

Brazil publishes how federal legislators spend public money, but in four sources that do not agree with each other.
Every source has its own identifiers, the same person appears under different names, files are revised in place, and
some fields contain personal data. Cotagraph loads them, decides who is who, and serves the result as pages,
indicators and a graph.

The hard part is trusting the totals, not drawing the graph. Most of the decisions below exist for that reason.

## One load, from source to screen

```mermaid
flowchart TB
    subgraph TX["1 · One PostgreSQL transaction, under a lock"]
        direction LR
        SRC["Official source<br/>one year or one snapshot"] --> STAGE["Stage, validate,<br/>hash every row"]
        STAGE --> REPLACE["Delete the old partition,<br/>insert the new one"]
        REPLACE --> CHECK{"Rows and R$<br/>equal to the<br/>source?"}
    end
    subgraph AFTER["2 · After the commit"]
        direction LR
        PG[("PostgreSQL<br/>source of truth")] --> VIEWS["Refresh the<br/>read model"]
        VIEWS --> NEO[("Neo4j<br/>rebuilt whole")]
        VIEWS --> API["FastAPI"]
        NEO --> API
        API --> UI["React"]
    end
    BACK["Roll back<br/>the previous data stays"]
    TX -->|equal| AFTER
    TX -->|different| BACK
```

Readers keep seeing the previous data until the commit. The graph is rebuilt in a transaction of its own.

## Five decisions worth discussing

### 1. Replace a whole partition and reconcile it, instead of upserting rows

- **Why:** the first loader used upserts with a key that was too coarse. An audit found about 72 thousand quota rows
  (R$ 10.2 million) lost and refunds ignored, which overstated the net total by about R$ 27 million.
- **Decision:** a source and a period form a partition. Each load replaces it, then compares row count and amount with
  the source. A difference rolls everything back.
- **Alternatives:** row-level upsert, or change data capture.
- **Cost:** unchanged rows are rewritten, there is no row-level history between loads, and the partition is held in
  memory while it is staged.
- **Look at:** [`partition_load.py`](../../ingestion/pipelines/partition_load.py),
  [ADR-019](adr/ADR-019-faithful-loads-and-data-profiles.md).

### 2. PostgreSQL is the truth, Neo4j is a copy that can be thrown away

- **Why:** two databases that can both be written to will eventually disagree.
- **Decision:** loaders write only to PostgreSQL. One loader rebuilds the graph from it, in a single transaction. If
  the rebuild fails, the previous graph stays online.
- **Alternatives:** incremental graph updates, or a rebuild in batches.
- **Cost:** memory grows with the graph. A measured build of 464,822 elements needed a 2.6 GiB transaction pool, and
  the default rebuild now runs with a 5 GiB heap. The graph also lags PostgreSQL between a load and its rebuild.
- **Revisit when** the graph no longer fits one transaction. Batches would then need a versioned graph, so
  that readers never see half of a rebuild.
- **Look at:** [`v2_graph_loader.py`](../../ingestion/pipelines/v2_graph_loader.py),
  [ADR-022](adr/ADR-022-v2-switch-over-and-graph-projection.md), and the
  [measurements](../data/p3_5_rehearsal_2026-11.md).

### 3. When the identity is ambiguous, do not merge

- **Why:** matching people across the two houses by name alone was wrong in 12 of 127 cases.
- **Decision:** match on civil name plus birth date, record the confidence and the method of every link, and send an
  ambiguous record to a review table as a separate person.
- **Alternatives:** fuzzy matching with automatic merges.
- **Cost:** some duplicates wait for a manual review. A wrong merge would put one person's spending on another
  person's page, and it is much harder to undo.
- **Look at:** [`identity_resolution.py`](../../ingestion/pipelines/identity_resolution.py),
  [ADR-018](adr/ADR-018-person-mandate-author-identity.md). ADR-010, ADR-011 and ADR-012 are the attempts it replaced.

### 4. Components have to earn their place, and one of them is still on trial

- **Redis was removed.** It was started and checked at every boot, and nothing used it
  ([ADR-017](adr/ADR-017-remove-redis-until-needed.md)).
- **Neo4j stayed, and it is the decision most open to challenge in this copy.** It was chosen for questions with several hops
  ([ADR-001](adr/ADR-001-neo4j.md)), but the API here only returns the direct neighbors of a node. PostgreSQL alone
  could do that.
- **Cost:** a second database to run, back up and explain, until the longer paths are served.
- **Look at:** [`queries/graph.py`](../../backend/app/queries/graph.py).

### 5. Personal data is refused at the door

- **Why:** all the data is public, but Brazil's data protection law (LGPD) still applies to it.
- **Decision:** taxpayer numbers (CPF) found inside company names are masked before they are stored. The registry
  loader refuses to commit a run of digits that looks like one. Legislators are told apart from people with the same name
  through a keyed hash, not through the digits.
- **Alternatives:** store everything and hide it in the interface.
- **Cost:** some links between people and companies cannot be confirmed automatically.
- **Look at:** [`cpf_mask.py`](../../ingestion/pipelines/cpf_mask.py),
  [ADR-028](adr/ADR-028-rfb-registry-enrichment-and-qsa-privacy.md),
  [ADR-032](adr/ADR-032-legislator-cpf-mask-hash.md).

## Rules that hold everywhere

- The browser never talks to a database.
- API routers contain no SQL and no Cypher. Queries live in `backend/app/queries/`.
- Fact loaders never write to the graph.
- Nothing is merged automatically when more than one person matches.
- A failed load leaves the previous data in place and is recorded in `dataset_partition`.

## Read the code in this order

1. [`ingestion/pipelines/partition_load.py`](../../ingestion/pipelines/partition_load.py): the transaction every load goes through.
2. [`ingestion/pipelines/identity_resolution.py`](../../ingestion/pipelines/identity_resolution.py): the matching rules, listed at the top of the file.
3. [`ingestion/pipelines/v2_graph_loader.py`](../../ingestion/pipelines/v2_graph_loader.py): start at `rebuild_v2_graph`.
4. [`backend/app/routers/graph.py`](../../backend/app/routers/graph.py) and [`backend/app/queries/graph.py`](../../backend/app/queries/graph.py): one request, from the route to the query.
5. [`backend/tests/`](../../backend/tests/) and [`ingestion/tests/`](../../ingestion/tests/): they run against real databases, without mocks.

## What this is not

- It is not deployed. The free-tier cloud plan in [ADR-008](adr/ADR-008-free-tier-cloud.md) was never carried out;
  it runs locally with Docker Compose.
- It has no login, no cache and no scheduler. Loads are started by hand.
- The indicators are statistics about public data. They are not evidence of wrongdoing by anyone.
