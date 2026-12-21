---
id: diagrams-all
title: "System Diagrams — All Mermaid Diagrams"
type: diagram
status: current
tags: [diagrams, mermaid, architecture, erd, sequence, cicd, ux]
created: 2026-04-07
updated: 2026-11-28
summary: "All Mermaid diagrams, reconciled with the code: logical architecture (as built, local), the Data foundation v2 PostgreSQL ERD (the legacy deputy-centric tables were dropped in P3-7), the v2 Neo4j graph projection, the v2 ETL flow, planned deployment, planned CI/CD, /graph/expand request sequence, frontend component tree, user journey."
---

# System Diagrams — Cotagraph

All Mermaid diagrams in one place. Updated: 2026-11-11. Diagrams 5 and 6 describe **planned** infrastructure that does not exist yet; everything else reflects the code.

---

## 1. Logical Architecture (Component View — as built)

```mermaid
graph TB
    subgraph Client["Client (Browser)"]
        UI["React 19 + Vite + TS<br/>TanStack Query<br/>Cytoscape.js · Recharts · D3"]
    end

    subgraph APILayer["API Layer"]
        API["FastAPI<br/>/api/v1/* · /health<br/>OpenAPI at /docs"]
    end

    subgraph DataLayer["Data Layer"]
        PG["PostgreSQL 17<br/>Source of truth<br/>v2 facts + read model<br/>pg_trgm search"]
        Neo4j["Neo4j 5 + APOC<br/>Derived v2 projection<br/>Person · CollectiveAuthor · Supplier"]
    end

    subgraph Ingestion["Ingestion (run manually: make data-v2)"]
        ETL["Python pipelines<br/>replace-by-partition to PG<br/>read-model refresh<br/>graph rebuild (one tx)"]
    end

    subgraph External["External Sources"]
        CGU["CGU EmendasParlamentares.zip<br/>dadosabertos-download.cgu.gov.br"]
        ZIP["Câmara CEAP ZIPs<br/>camara.leg.br/cotas"]
        CamAPI["Câmara and Senado open-data APIs<br/>identity · CEAPS"]
    end

    UI -->|"HTTP /api/v1/* (Vite proxy in dev)"| API
    API -->|"SQL (asyncpg)"| PG
    API -->|"Cypher (async driver)"| Neo4j
    ETL -->|"replace by partition"| PG
    ETL -->|"rebuild from PG"| Neo4j
    CGU --> ETL
    ZIP --> ETL
    CamAPI --> ETL
```

---

## 2. PostgreSQL — retired legacy model

The pre-v2 deputy-centric tables (`deputies`, `beneficiaries`, `amendments`, `ceap_expenses`,
`sync_logs`) and the `company_totals` view (migrations 001–007, 010) were dropped by migration 014 in
P3-7; what replaced each is in `architecture/database_schema.md` § "Retired legacy schema". The current
schema is §§ 2.1–2.2 (migrations 009, 011, 015 and 018; migration 017 adds `photo_url`, migration 021 adds `person.cpf_mask_hash`); migrations 012, 013 and 016 add only derived objects (views,
functions, indexes), listed in `architecture/database_schema.md` § "v2 read model" and § "Indicator views".

---

## 2.1 Data foundation v2 (Phase 1)

```mermaid
erDiagram
    person {
        serial id PK
        text civil_name
        text civil_name_norm
        text display_name
        date birth_date
        char(64) cpf_hash
        char(64) cpf_mask_hash
        timestamptz created_at
        timestamptz updated_at
    }
    person_identity {
        serial id PK
        integer person_id FK
        text source
        text source_id
        text confidence
        text method
        text photo_url
        timestamptz created_at
    }
    mandate {
        serial id PK
        integer person_id FK
        text house
        text house_member_id
        integer legislature
        date start_date
        date end_date
        text party
        char(2) uf
        text source_mandate_id
    }
    author {
        serial id PK
        text kind
        text siop_code
        integer mandate_id FK
        text display_name
        char(2) uf
    }
    identity_review {
        serial id PK
        text source
        text source_id
        integer_array candidate_person_ids
        text reason
        text status
        text note
        timestamptz created_at
        timestamptz resolved_at
    }
    supplier {
        serial id PK
        text natural_key
        char(14) cnpj
        text kind
        text canonical_name
        text_array aliases
        integer mandate_id FK
        text note
        timestamptz created_at
        timestamptz updated_at
    }
    quota_expense {
        bigserial id PK
        text house
        integer mandate_id FK
        text holder_label
        integer year
        smallint month
        date expense_date
        text category
        text specification
        integer supplier_id FK
        text supplier_name
        text document_number
        text document_type
        integer installment
        text source_document_id
        numeric gross_brl
        numeric glosa_brl
        numeric net_brl
        numeric refund_brl
        text source_file
        char(64) source_row_hash
        timestamptz loaded_at
    }
    dataset_partition {
        serial id PK
        text source
        text partition_key
        timestamptz loaded_at
        integer source_rows
        integer persisted_rows
        numeric source_sum_brl
        numeric persisted_sum_brl
        text profile
        text status
        jsonb stats
        text error
    }

    person ||--o{ person_identity : "has"
    person ||--o{ mandate : "holds"
    mandate ||--o{ author : "acts as"
    mandate ||--o{ supplier : "owns aggregate"
    mandate ||--o{ quota_expense : "incurs"
    supplier ||--o{ quota_expense : "receives"
```

Phase 1 as built by migration 009. Migration 011 later replaced `author.mandate_id` with `person_id` + `house` and added supplier/mandate columns; see 2.2.

## 2.2 Data foundation v2 (Phase 2)

Migration 011 (ADR-021): `author` points to `person` + `house`; `mandate.display_name`, `supplier.legal_nature/uf/municipality`; new `amendment` and `amendment_payment`. Migration 015 (ADR-023) adds `amendment_convenio`; migration 018 (ADR-028) adds the Receita Federal registry tables `supplier_registry`, `supplier_partner` and `registry_lookup` (not shown with every column). Only the entities touched by Phase 2, 015 and 018 are shown; the rest are in 2.1.

```mermaid
erDiagram
    person {
        serial id PK
    }
    mandate {
        serial id PK
        integer person_id FK
        text display_name
    }
    author {
        serial id PK
        text kind
        text siop_code
        integer person_id FK
        text house
        text display_name
        char(2) uf
    }
    supplier {
        serial id PK
        text natural_key
        char(14) cnpj
        text kind
        text canonical_name
        text legal_nature
        char(2) uf
        text municipality
    }
    amendment {
        serial id PK
        text code
        boolean synthetic_code
        text type
        integer author_id FK
        integer year
        text number
        text function
        text subfunction
        text locality
        timestamptz created_at
        timestamptz updated_at
    }
    amendment_payment {
        bigserial id PK
        integer amendment_id FK
        text type
        date payment_month
        integer beneficiary_supplier_id FK
        boolean beneficiary_masked
        text beneficiary_type
        char(2) uf
        text municipality
        numeric value_brl
        text indicated_by_name
        integer indicated_by_person_id FK
        text source_file
        char(64) source_row_hash
        timestamptz loaded_at
    }
    amendment_convenio {
        serial id PK
        integer amendment_id FK
        text convenio_number
        text type
        text convenente_name
        integer convenente_supplier_id FK
        text object_description
        date published_date
        numeric value_brl
        text source_file
        char(64) source_row_hash
        timestamptz loaded_at
    }
    supplier_registry {
        integer supplier_id PK
        char(8) cnpj_basico
        text legal_name
        numeric share_capital_brl
        date opening_date
        text registration_status
        text cnae_main
        text snapshot
    }
    supplier_partner {
        serial id PK
        integer supplier_id FK
        text partner_kind
        text partner_name
        text partner_name_norm
        text partner_document "RFB mask, never a CPF"
        text qualification
        date entry_date
        text snapshot
    }
    registry_lookup {
        text snapshot PK
        text kind PK
        text code PK
        text label
    }

    person ||--o{ mandate : "holds"
    person ||--o{ author : "resolves to"
    author ||--o{ amendment : "authors"
    amendment ||--o{ amendment_payment : "funds"
    amendment ||--o{ amendment_convenio : "agreed in"
    supplier |o--o{ amendment_convenio : "convenente (name match, may be NULL)"
    supplier ||--o| supplier_registry : "enriched by (RFB)"
    supplier ||--o{ supplier_partner : "QSA (RFB)"
    supplier ||--o{ amendment_payment : "receives"
    person ||--o{ amendment_payment : "indicates"
```

---

## 3. Neo4j Graph Model (Nodes and Edges)

```mermaid
graph LR
    P1["(:Person)<br/>person_id · name<br/>roles · party · uf · house"]
    C1["(:CollectiveAuthor)<br/>author_id · kind<br/>(bancada · comissao · relator · unresolved)"]
    S1["(:Beneficiary:Supplier)<br/>supplier_id · cnpj · kind<br/>payer_count"]
    S2["(:Beneficiary:Supplier)<br/>airline_no_cnpj<br/>supplier_id · natural_key"]

    P1 -->|":SENT_AMENDMENT<br/>value_brl · edge_count · years · by_type"| S1
    C1 -->|":SENT_AMENDMENT"| S1
    P1 -->|":PAID_VIA_QUOTA<br/>value_brl · expense_count · years · by_house"| S2
```

The v2 projection (`architecture/graph_schema.md`): one pair-aggregate relationship per endpoint pair,
graph-eligible suppliers only (CC-2), rebuilt from PostgreSQL in one transaction under the profile's
budget and year window. The legacy `:Deputy` / `:Beneficiary {cnpj_cpf}` graph was removed in P3-7.

---

## 4. ETL Data Flow (Ingestion Pipelines)

```mermaid
flowchart TD
    subgraph Sources
        I1["Câmara / Senado identity APIs"]
        Z1["Câmara CEAP ZIPs<br/>camara.leg.br/cotas/Ano-{year}.csv.zip"]
        S1["Senado CEAPS JSON"]
        G1["CGU EmendasParlamentares.zip"]
        R1["Receita Federal CNPJ release<br/>(7.8 GB/month, streamed, supplier universe only)"]
    end

    subgraph PG["PostgreSQL (replace by partition, reconciled)"]
        PG1["person · person_identity · mandate<br/>identity_review"]
        PG2["quota_expense (camara, senado)<br/>supplier"]
        PG3["author · amendment · amendment_payment<br/>supplier"]
        PG4["read-model refresh<br/>supplier_totals · person_current_mandate · person_totals<br/>indicator_* (9 views)"]
        PG6["supplier_registry · supplier_partner<br/>registry_lookup (make rfb, not in data-v2)"]
        PG5["dataset_partition (every attempt)"]
    end

    subgraph NEO["Neo4j"]
        N1["v2_graph_loader<br/>budget preflight → one-transaction rebuild<br/>→ in-tx reconciliation"]
    end

    I1 --> PG1
    Z1 & S1 --> PG2
    G1 --> PG3
    R1 --> PG6
    PG2 & PG3 -.->|"supplier universe (CNPJs)"| PG6
    PG1 --> PG2 & PG3
    PG2 & PG3 --> PG4 --> N1
    PG1 & PG2 & PG3 & PG4 & PG6 & N1 --> PG5
```

`make data-v2` = `identity`, `ceap-v2`, `ceaps`, `amendments-v2`, `graph-v2`. `make rfb` (ADR-028) is run on its own after
the suppliers are loaded and never feeds Neo4j. The legacy loaders were removed in P3-7 (`data/etl_pipeline.md`).

---

## 5. Deployment — Physical View (PLANNED, not deployed)

Target per ADR-008 / `docs/infrastructure/free_tier_stack.md`. Today everything runs locally under Docker Compose (Diagram 1).

```mermaid
graph TB
    subgraph Internet
        User["User Browser"]
    end
    subgraph FE["Frontend hosting (free tier)"]
        VCL["Static React bundle<br/>CDN"]
    end
    subgraph BE["Backend hosting (free tier)"]
        GCR["FastAPI container"]
    end
    subgraph DBs["Managed DBs (free tiers)"]
        SUP["Managed PostgreSQL"]
        NEO["Neo4j AuraDB Free<br/>200k nodes+rels cap"]
    end
    subgraph Jobs["Scheduled ingestion (not built)"]
        GHA["Scheduler<br/>ETL container"]
    end

    User -->|HTTPS| VCL
    VCL -->|"/api/*"| GCR
    GCR --> SUP
    GCR --> NEO
    GHA -->|ETL| SUP
    GHA -->|ETL| NEO
```

---

## 6. CI/CD Pipeline (PLANNED, not built)

There are no CI workflows in the repository. Today verification is manual: `docker compose exec backend python -m pytest tests/` (real PostgreSQL + Neo4j), the ingestion test suite, `npm run build` (`tsc --noEmit && vite build`), and Playwright (`frontend/tests/missions.spec.ts`).

```mermaid
flowchart LR
    Dev["git push<br/>feature branch"]

    subgraph CI["CI (planned)"]
        Build["tsc --noEmit · docker build"]
        Test["pytest backend + ingestion<br/>(real PG + Neo4j services)"]
        E2E["Playwright missions"]
    end

    PR["Pull Request"]

    subgraph CD["CD on master (planned)"]
        DeployBE["Deploy backend"]
        DeployFE["Deploy frontend"]
    end

    Dev --> Build --> Test --> E2E --> PR
    PR -->|merge| DeployBE
    PR -->|merge| DeployFE
```

---

## 7. Request Flow — Graph Expansion (Sequence)

```mermaid
sequenceDiagram
    actor User
    participant GE as GraphExplorer
    participant TQ as TanStack Query
    participant API as FastAPI
    participant PG as PostgreSQL
    participant Neo4j

    User->>GE: open /graph/deputy_204554?limit=10
    GE->>TQ: useQuery(["graphExpand", id, limit, edgeType, maxPayers])
    GE->>TQ: useQuery(["graphEntityName", "deputy", 204554])
    alt fresh in browser cache (staleTime 60s)
        TQ-->>GE: cached data
    else cache miss
        TQ->>API: GET /api/v1/graph/expand/deputy_204554?limit=10
        API->>PG: resolve deputy_204554 → person (person_identity)
        API->>Neo4j: MATCH (center:Person)-[r]-(other) WHERE type filter AND payer_count filter
        Neo4j-->>API: center + pair relationships
        API->>API: rank neighbours by value, cap at limit
        API-->>TQ: 200 { center, nodes, edges, truncated, total_neighbours }
        TQ->>API: GET /api/v1/deputies/204554
        API->>PG: resolve the person, read person_totals
        API-->>TQ: 200 { name, ... }
        TQ-->>GE: data
    end
    GE->>GE: GraphCanvas renders (cose layout)
    User->>GE: click deputy node → NodeInfoCard → "Ver perfil completo"
    GE->>User: navigate /deputies/:id (state.graphUrl for "voltar")
```

No server-side cache: every miss goes to Neo4j.

---

## 8. Frontend Component Tree

```mermaid
graph TD
    Main["main.tsx<br/>QueryClientProvider · BrowserRouter<br/>Suspense · React.lazy"]
    Main --> AppShell["AppShell<br/>TopBar · MobileNav"]
    AppShell --> SB["SearchBox<br/>/search · combobox"]
    AppShell --> Dash["Dashboard  /"]
    AppShell --> Deps["People  /people · /deputies<br/>Parlamentares"]
    AppShell --> DepD["PersonDetail<br/>/people/:id · /deputies/:id"]
    AppShell --> AuthD["AuthorDetail<br/>/authors/:id"]
    AppShell --> AmendD["AmendmentDetail<br/>/emendas/:code"]
    AppShell --> IndD["Indicators<br/>/indicadores · disclaimer · Excel / CSV"]
    AppShell --> Comp["CompanyDetail  /companies/:cnpj"]
    AppShell --> SuppD["SupplierDetail  /suppliers/:id"]
    AppShell --> GE["GraphExplorer  /graph · /graph/:entityId"]

    Dash --> SC1["ds/StatTile ×4"]
    Dash --> BL1["ds/BarList top spenders"]
    Dash --> DPN1["ds/DataProfileNote"]
    Deps --> Filters["house/party/state Select"]
    Deps --> DTable1["ds/DataTable parlamentares"]
    DepD --> MT["MandatesTable"]
    DepD --> Quota["QuotaSection<br/>Cota parlamentar"]
    DepD --> Amend["AmendmentsSection<br/>emendas · charts"]
    AuthD --> Amend2["AmendmentsSection<br/>emendas · charts"]
    Amend -.-> AmendD
    Amend2 -.-> AmendD
    AmendD --> SC4["ds/StatTile ×4"]
    AmendD --> Flow["amendments/AmendmentFlowChart<br/>money trail flow"]
    AmendD --> ConvTable["ds/DataTable convênios<br/>ds/ExternalLink"]
    AmendD --> BenTable["ds/DataTable beneficiários"]
    IndD --> Scatter["indicators/IndicatorScatter<br/>scatter plot"]
    Comp --> SP["SupplierPage"]
    SuppD --> SP
    SP --> SC3["ds/StatTile ×3"]
    SP --> Chart3["ds/ChartCard by year"]
    SP --> Payers["ds/DataTable payers"]
    GE --> Panel["controls: limit · edge_type · max_payers · scope<br/>zoom · legend · truncation stats"]
    GE --> Canvas["GraphCanvas<br/>Cytoscape.js"]
    Canvas --> Card["NodeInfoCard"]
```

---

## 9. User Journey

```mermaid
journey
    title Cotagraph User Journey (as built)
    section Discovery
      Land on Painel with totals: 4: User
      See top spenders list: 4: User
    section Search
      Search parlamentar, author or company: 5: User
      See grouped results: 5: User
      Open a company page: 5: User
    section Company
      See total received and by-year chart: 5: User
      See which deputies/senators paid it: 5: User
      Open a payer parlamentar: 4: User
    section Person
      See amendments and Cota parlamentar breakdown: 5: User
      Click Ver no grafo: 4: User
    section Graph
      See top neighbours by value: 4: User
      Filter by connection type and max payers: 3: User
      Click a node for details: 4: User
    section Share
      Copy shareable graph URL: 4: User
```
