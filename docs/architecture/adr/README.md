# Architecture decision records

One file per decision, in the order they were made. A decided record is not rewritten: when a decision changes, a new
record replaces it, and the old one gets a pointer. That is why this folder also keeps decisions that turned out wrong.

New here? Read the [ten-minute tour](../README.md) first. If you only open three records, open
[ADR-019](ADR-019-faithful-loads-and-data-profiles.md) (loading data that can be trusted),
[ADR-018](ADR-018-person-mandate-author-identity.md) (who is who) and
[ADR-017](ADR-017-remove-redis-until-needed.md) (removing a component, in one page).

## Storage and graph

| ADR | Decision | Today | Notes |
| --- | --- | --- | --- |
| [001](ADR-001-neo4j.md) | Neo4j for graph queries | In use, locally | Chosen for multi-hop questions; this copy serves one hop. No managed cloud, no GDS |
| [002](ADR-002-postgresql.md) | PostgreSQL as the source of truth | In use | The graph can always be rebuilt from it |
| [013](ADR-013-graph-model-and-company-aggregates.md) | What is a graph node, and company totals | Amended by 015 and 019 | Party, state and city are properties, not nodes |
| [014](ADR-014-postgres-trigram-search.md) | Search with PostgreSQL trigrams | In use | No Elasticsearch |
| [015](ADR-015-unified-beneficiary-payer-count.md) | One payer count for both kinds of spending | In use |  |
| [017](ADR-017-remove-redis-until-needed.md) | Remove Redis until something needs it | In use | Amends 008 |
| [022](ADR-022-v2-switch-over-and-graph-projection.md) | Switch to the second data model; the graph is a rebuilt projection | In use | The longest record; read its Decision section first |

## Data loading and identity

| ADR | Decision | Today | Notes |
| --- | --- | --- | --- |
| [007](ADR-007-ingestion-separation.md) | Ingestion in its own container | In use | Run by hand; the scheduled runs were never built |
| [010](ADR-010-deputy-identity-resolution.md) | Câmara ID as the deputy's identity | **Superseded by 018** | First attempt |
| [011](ADR-011-deputy-identity-match-key-errata.md) | Match by name only | **Superseded by 018** | Corrects 010 |
| [012](ADR-012-accent-insensitive-identity.md) | Ignore accents when matching | **Superseded by 018** | Corrects 010 and 011 |
| [018](ADR-018-person-mandate-author-identity.md) | Person, mandate and author as separate things | Amended by 021 | Never merges when the match is ambiguous |
| [019](ADR-019-faithful-loads-and-data-profiles.md) | Replace a partition and reconcile it with the source | In use | Start here for the data pipeline |
| [021](ADR-021-amendment-authors-person-house.md) | Amendment authors point to a person and a house | In use | Amends 018 |
| [023](ADR-023-amendment-convenios-and-external-links.md) | Convênios and links to the official portals | In use |  |
| [028](ADR-028-rfb-registry-enrichment-and-qsa-privacy.md) | Company registry, partners and privacy rules | Partly superseded by 030 | 029 also replaces three of its clauses |
| [029](ADR-029-rfb-multiline-records-and-zip-cache-until-success.md) | Records that span lines; keep downloads until the load succeeds | In use | Written after the first real load failed |
| [030](ADR-030-rfb-own-establishment-and-matriz-flag.md) | Find the head office by its flag, not by its number | In use |  |
| [032](ADR-032-legislator-cpf-mask-hash.md) | Keyed hash to tell apart people with the same name | In use | Raw digits are never stored |

## API, interface and indicators

| ADR | Decision | Today | Notes |
| --- | --- | --- | --- |
| [003](ADR-003-fastapi.md) | FastAPI for the API | In use |  |
| [004](ADR-004-react-vite.md) | React, Vite and TypeScript | In use |  |
| [005](ADR-005-cytoscapejs.md) | Cytoscape.js to draw the graph | In use |  |
| [006](ADR-006-search-first-ux.md) | Start from search, not from a full graph | In use |  |
| [016](ADR-016-design-system-and-visual-identity.md) | Design system, light and dark themes | In use |  |
| [020](ADR-020-backend-thin-routers-query-modules.md) | Thin routers over query modules | In use | No generic repository layer, on purpose |
| [024](ADR-024-concentration-indicators.md) | Concentration indicators with neutral wording | Partly superseded by 026 |  |
| [025](ADR-025-official-parliamentarian-photos.md) | Official photos stored as links | In use |  |
| [026](ADR-026-indicator-downloads-clean-csv-and-readme.md) | Clean CSV with a separate notes file | In use | Extended by 027 |
| [027](ADR-027-indicator-excel-downloads.md) | Excel as the main download | In use |  |
| [031](ADR-031-shared-partner-indicator.md) | Indicator of a partner shared by paid entities | In use |  |

## Process and hosting

| ADR | Decision | Today | Notes |
| --- | --- | --- | --- |
| [008](ADR-008-free-tier-cloud.md) | Free-tier cloud hosting | **Never deployed** | Amended by 017 |
| [009](ADR-009-testing-strategy.md) | Integration tests against real databases | In use |  |
