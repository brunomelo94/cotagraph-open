---
id: arch-frontend-components
title: "Frontend Components — React + Cytoscape.js"
type: architecture
status: decided
tags: [frontend, react, vite, typescript, cytoscape, tanstack-query, components, search]
related: [architecture/adr/ADR-004-react-vite, architecture/adr/ADR-005-cytoscapejs, architecture/adr/ADR-006-search-first-ux, architecture/api_contracts, diagrams/all_diagrams]
created: 2026-04-07
updated: 2026-11-28
summary: "Routes, page/component tree, API client, TanStack Query usage and Cytoscape.js integration as built in frontend/src. Pages: Dashboard, People (Parlamentares), PersonDetail, AuthorDetail, AmendmentDetail (/emendas/:code, 3-column Money Trail Sankey, convênios and official-portal links), Indicators (/indicadores, neutral statistical indicators with interactive scatter plot, Excel (primary) and CSV downloads, companion LEIA-ME texts, download feedback and the mandatory disclaimer), CompanyDetail/SupplierDetail, CompaniesIndex, GraphExplorer; AppShell with top-bar SearchBox and React.lazy() route code splitting. Discovers the read source from /meta/data-profile; since P3-7 the backend serves only v2, so the legacy fallback branches are inactive. No Zustand."
---

# Frontend Components — React + Vite + TypeScript

**Ground truth:** `frontend/src/` — `main.tsx` (routes), `pages/`, `components/`, `api/client.ts`, `api/types.ts`, `lib/` (labels, links, data-profile helpers), `hooks/`. User-facing text is Portuguese.

## Routing (react-router-dom 7, `main.tsx`)

All routes render inside `AppShell` (TopBar at ≥1024px, MobileNav drawer and search dialog below). All pages are fully migrated to the Arquivo design system.

| Route | Page | Data (API) |
| --- | --- | --- |
| `/` | `Dashboard` | `/stats/summary`, `/stats/timeline`, `/graph/top-spenders?limit=10`, data profile |
| `/people`, `/deputies` | `People` (Parlamentares) | v2: `/people` (house, party, UF in URL params `house`/`party`/`state`, 50/page); legacy: `/deputies` (party, state) |
| `/people/:personId` | `PersonRoute` → `PersonDetail` | `/people/{id}`, `/people/{id}/peer-distribution`, `/people/{id}/amendments`, `/people/{id}/quota` (v2) |
| `/deputies/:camaraId` | `DeputyRoute` → `PersonDetail` | `/deputies/{id}` (+ `/amendments`, `/ceap`) under both sources; under v2 it redirects to `/people/{person_id}` (CC-1 compatibility) |
| `/authors/:authorId` | `AuthorDetail` | `/authors/{id}`, `/authors/{id}/amendments` (v2 only); a person author redirects to its person page |
| `/emendas/:code` | `AmendmentDetail` | `/amendments/{code}` (v2); the author's `/people/{id}` for the photo; a code that is not a 12-digit SIOP code or `SI-` + 8 hex is a not-found page without a request |
| `/indicadores` | `Indicators` | `/indicators` (catalogue), `/indicators/{code}` (rows, 50/page; filters in the URL: `i` = indicator code, `natureza`, `autor`, `casa`, `uf`, `partido`, `ano`, `min`), data profile (v2; journalism plan A7); the download buttons fetch `/indicators/{code}/export.xlsx`, `/indicators/{code}/export.csv`, `/indicators/{code}/leia-me.txt`, `/indicators/{code}/{row_key}/evidence.xlsx`, `/indicators/{code}/{row_key}/evidence.csv` and `/indicators/{code}/{row_key}/leia-me.txt` (ADR-026, ADR-027) |
| `/companies` | `CompaniesIndex` | none (placeholder: points to the top-bar search; ranking is Stage 1b) |
| `/companies/:cnpj` | `CompanyDetail` → `SupplierPage` | `/companies/{cnpj}`, `/companies/{cnpj}/payers` (50/page), `/companies/{cnpj}/partners` (50/page; only when the profile has a `registry`, PR B2) |
| `/suppliers/:supplierId` | `SupplierDetail` → `SupplierPage` | `/suppliers/{id}`, `/suppliers/{id}/payers`, `/suppliers/{id}/partners` (v2 only; suppliers without CNPJ, i.e. a named airline, never have a registry) |
| `/graph` | `GraphExplorer` (no entity) | `/graph/top-spenders?limit=15` (v2 adds `scope=people|all`, URL param `scope`) |
| `/graph/:entityId` | `GraphExplorer` | `/graph/expand/{entityId}` + the entity's own API for the header (`person_`, `deputy_`, `author_`, `beneficiary_`, `supplier_` ids) |

Graph state lives in URL search params so views are shareable, e.g.
`/graph/person_294?limit=20&edge_type=quota&max_payers=10`. Defaults (`limit=10`, `edge_type=all`, no `max_payers`) are omitted from the URL. `edge_type=ceap` (the deprecated name) is still read as `quota`.

### Read source and data profile

The frontend was built to work against **both** read sources (P3-4); since P3-7 the backend serves only v2 (`/meta/data-profile` always answers 200), so every page takes its v2 branch and the legacy fallbacks below are inactive code kept for resilience (simplifying them away is a frontend follow-up). `hooks/useDataSource.ts` discovers the source from `GET /meta/data-profile` (200 = v2 with the `DataProfile`, 404 = legacy; any other failure degrades to legacy). The legacy-named routes answer under both sources with the legacy keys plus v2 fields, so `api/types.ts` models one type per concept (legacy keys required, v2 fields optional) and the pages degrade where a v2 field is absent (no type filter, no house breakdown, no mandates table under legacy). Only the pickers differ by source: the list endpoint (`/people` vs `/deputies`), the person route and the amendment summary (server-side `by_year`/`by_type` under v2; derived from the first 200 rows under legacy).

Everything that used to be a constant derives from data: the amendment year and type filters from the maintainer's own `by_year`/`by_type`, the quota year filter from `profile.quota_periods` (the legacy fallback is `CEAP_YEARS`), and the period/partial-data copy (`DataProfileNote`: "Dados carregados: emendas de 2025; cota parlamentar de 2025.", a warning when the profile loads only some amendment types, the graph profile note) from the profile. Labels, links and pt-BR terms live in `lib/labels.ts` (a deputy is never a senator: `roleLabel`, `houseLabel`, `authorKindLabel`, `amendmentTypeLabel`, `personHref`, `payerHref`, `supplierHref`, `searchItemHref`, `graphNodeHref`); `lib/dataProfile.ts` holds the profile-derived copy and years; `lib/ids.ts` treats ids outside `1…2³¹−1` as not found (the API answers 422 there).

---

## Component tree

```text
main.tsx  (QueryClientProvider → BrowserRouter → AppShell → Suspense + React.lazy Routes)
└── AppShell                         TopBar nav: Painel · Parlamentares (legacy: Deputados) · Empresas · Indicadores · Grafo (→ last graph URL from localStorage); MobileNav below 1024px
    ├── SearchBox                    top-bar combobox (search dialog on mobile) → /search; groups Parlamentares / Autores de emendas / Empresas; result → /people/:id, /deputies/:id, /authors/:id, /companies/:cnpj or /suppliers/:id
    ├── "← Voltar ao grafo" link     shown below TopBar when location.state.fromGraph is set
    │
    ├── Dashboard  /                 (Arquivo design system)
    │   ├── PageHeader               "Painel"; meta "Atualizado em {date}" only when last_sync_at is non-null
    │   ├── search hint + links      to /people and /graph
    │   ├── StatTile ×4              Parlamentares (v2; note "N deputados · M senadores"; legacy: Deputados) · Beneficiários · Total de emendas (amendment) · Cota parlamentar (ceap; note Câmara/Senado líquido under v2), in QueryState
    │   ├── DataProfileNote          period loaded + partial-data warning (v2)
    │   ├── MacroTimelineChart       lazy-loaded ChartCard "Emendas por tipo e Cota parlamentar": 4-step guided narrative (tap stepper + Anterior/Próximo), R$/% toggle, stacked SVG bars across the 5 amendment types (`--chart-1..6`), partial-year annotation, tap-to-inspect year breakdown and Cota scale comparison
    │   └── Section #top             "Quem mais enviou emendas": BarList (amendment tone), each row → person page
    │
    ├── People  /people, /deputies
    │   ├── PageHeader               "Parlamentares" (legacy: "Deputados") + total count
    │   ├── house (v2) / party / state ui/select   synced to URL params, clear button
    │   └── QueryState               handles loading/error/empty states
    │       ├── DataTable            Nome link, Cargo (v2: Deputado(a)/Senador(a) + "Câmara e Senado" for cross-house people), Partido, UF, Emendas (Money), Cota parlamentar (v2)
    │       └── Pagination           0-based page state
    │
    ├── PersonDetail  /people/:personId, /deputies/:camaraId   (Arquivo design system)
    │   ├── QueryState               loading / 404 "Parlamentar não encontrado" + recovery links / error
    │   ├── PageHeader               "Ficha · {Deputado(a) federal|Senador(a)|Parlamentar} · PARTIDO-UF" (from the current mandate), actions "Ver no grafo" (+ "Voltar ao grafo" via location.state.graphUrl)
    │   ├── Badge                    "Mandatos na Câmara e Senado" for a cross-house person (one page, both mandates)
    │   ├── StatTile ×3              Emendas (amendment) · Cota parlamentar (ceap; one líquido total, house breakdown note) · Ano mais recente
    │   ├── DataProfileNote
    │   ├── PeerBeeswarmChart        lazy-loaded ChartCard "Comparação com pares · {Casa}": deterministic horizontal beeswarm (`dodgeY`) of same-house peers with P25–P75 IQR band, median rule, highlighted person, metric (`Emendas`/`Cota parlamentar`/`Total unificado`) and period (`Em exercício`/`Todos na Casa`) toggles, tap-to-inspect peer chip
    │   ├── AmendmentsChart          "Emendas por ano" ChartCard (server-side by_year under v2)
    │   ├── QuotaSection             Section "Cota parlamentar por categoria", YearSelect (profile quota years), Tabs
    │   │                            Por categoria (BarList, house tag when both houses) / Fornecedores (DataTable → /companies/:cnpj or /suppliers/:id) / Por casa (both houses only); "Valores líquidos" caption (v2 only: legacy does not net refunds)
    │   ├── AmendmentsSection        Section "Emendas": TypeSelect ("Tipo de emenda", v2, options from the person's own types) + YearSelect (own years) + DataTable (Emenda → `/emendas/:code`, Tipo, Casa when both, Beneficiário → /companies/:cnpj, CNPJ, Ano, Valor, and Convênios — the amendment's convênio count — only when some row has convênios) + Pagination, 50/page
    │   └── Section "Mandatos"       v2: DataTable of mandates (house, role, legislature, party-UF, start, end)
    │
    ├── AuthorDetail  /authors/:authorId   (v2; not a person page)
    │   ├── PageHeader               "Ficha · Bancada estadual | Comissão | Relator-geral | Autor de emendas · UF", meta "Código SIOP …"; an unresolved author's h1 is "Autor pendente de identificação" (CC-5)
    │   ├── note (unresolved)        Badge "Não é uma pessoa" + explanation: not in any parliamentarian's totals; source name shown as a labelled fact
    │   └── StatTile ×3, AmendmentsChart, AmendmentsSection (same components as a person)
    │
    ├── AmendmentDetail  /emendas/:code   (v2; journalism plan A4, ADR-023 §5-§6)
    │   ├── QueryState               loading / 404 or a malformed code → h1 "Emenda não encontrada" + recovery links / error
    │   ├── PageHeader               "Ficha · Emenda · {tipo}", h1 "Emenda {code}", meta "Ano {year}", action `ExternalLink` "Ver emenda no Portal da Transparência" (button look; absent for a synthetic `SI-…` code)
    │   ├── StatTile ×4              Total pago (payments only; note says it excludes the convênios' value) · Pagamentos · Período (MM/AAAA) · Convênios
    │   ├── author card              "Autor da emenda": a parliamentarian shows the `Avatar` (`md`) from `/people/{id}`, name → person page, role and party-UF; a collective author → `/authors/{id}`; an unresolved code is "Autor pendente de identificação" + "Não é uma pessoa" (CC-5)
    │   ├── attributes (dl)          Tipo, Ano da emenda, Número, Função, Subfunção, Localidade do gasto (only those present)
    │   ├── AmendmentFlowChart       ChartCard "Trilha do dinheiro: Autor → Beneficiários → Convênios" (`d3-sankey` on ≥640px when payments exist, vertical 3-stage flow below 640px or when zero positive payments; flags payment intermediaries such as Banco do Brasil and renders convênios separately with dashed strokes as valor pactuado)
    │   ├── Section "Convênios vinculados"   caption "O valor do convênio é o valor pactuado…: não é pagamento e não entra nos totais"; DataTable (Convênio, Objeto, Convenente → supplier page only when the API matched one, Publicação, Tipo, "Valor do convênio (valor pactuado, não é pagamento)", `external` columns "Ver no Portal da Transparência" and "Ver no TransfereGov"); empty state "Nenhum convênio vinculado a esta emenda (emendas Pix e transferências fundo a fundo não usam convênio)."
    │   ├── Section "Beneficiários"  DataTable (name → supplier page, CNPJ, Total pago, Pagamentos, `external` "Ver empresa no Portal da Transparência" when the API sends it); a masked individual aggregate gets no link
    │   └── Section "Pagamentos por ano"  only when the payments span more than one year
    │
    ├── Indicators  /indicadores   (v2; journalism plan A7, CC-5 option A, ADR-024)
    │   ├── PageHeader               label "Auditoria cívica", h1 "Indicadores de Concentração e Recorrência"
    │   ├── MethodologyBanner        `<aside role="note">` with the full mandatory disclaimer (`DISCLAIMER_PT`, verbatim from `data/indicators_methodology.md`); always shown, outside the query, no control to close or collapse it
    │   ├── DataProfileNote          period loaded (the indicators measure whatever is loaded)
    │   ├── QueryState               the catalogue (`/indicators`): loading / error / not-found as a section
    │   ├── Section "Indicadores"    IndicatorPicker: nine cards (`aria-pressed`: grain, title, one-sentence rule, row count); the selected one is the URL param `i` (default: the first)
    │   ├── Section {title}          IndicatorDetail: the rule, every threshold, "Ordenado por" and the short reminder ("Padrão estatístico: não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade …"), so the disclaimer travels with every indicator
    │   └── Section "Resultados"     IndicatorFilters (only the filters the indicator's `filters[]` lists: "Natureza jurídica" — Empresas (fins lucrativos) / Entidades sem fins lucrativos / Entes públicos / Outras naturezas ou não informada —, "Tipo de autor" where it has more than one option, "Casa", "UF", "Partido", "Ano" from the data profile years of the indicator's sources, "Valor mínimo (R$)" applied on Enter or blur; "Limpar filtros") · DownloadPanel (`data-testid="download-panel"`: the row count and the filters in use before the click — "O arquivo traz todas as N linhas dos filtros escolhidos (…)" —, `DownloadButton`s "Baixar planilha (Excel)" (primary, bordered; `data-testid="download-list-xlsx"`), "Baixar CSV (usuários avançados de planilhas)" (`download-list`) and "Baixar LEIA-ME (.txt)", all keyed by the filters, a help note (`download-help`: the Excel file opens everywhere, and what to do if accents look wrong in a CSV) and a `<details>` "Ver o LEIA-ME deste arquivo" that fetches the LEIA-ME text on open) · IndicatorScatter (ChartCard with interactive SVG scatter plot over up to the top 200 ranked rows using `d3-scale`/`d3-array`, dashed threshold rules, colorblind-safe legal-nature shapes with static visual legend, and tap-to-pin entity detail) · total ("N linhas", `data-testid="indicator-total"`) · IndicatorTable (`DataTable`, per-indicator columns; the supplier → `/companies/:cnpj` or `/suppliers/:id`, the payer → `/people/:id` or `/authors/:id`; for `dirigente_comum` the cell "Entidades (parcela do parlamentar · caminho)" lists every entity of the set as a link with its share and payment path, and the scatter puts the parliamentarian first, the smallest share on X and the money on a log Y, with no threshold rule; a last column per row with `DownloadButton`s "Baixar evidências (Excel)", "Baixar evidências (CSV)" and "Baixar LEIA-ME (.txt)") · Pagination (50/page); a filter the indicator lacks in the URL is dropped, never sent (the API answers 422 for it)
    │
    ├── CompaniesIndex  /companies
    │   └── PageHeader + pointer text to the top-bar search (ranking *planned*, Stage 1b)
    │
    ├── CompanyDetail / SupplierDetail  /companies/:cnpj, /suppliers/:supplierId   (QueryState: not-found → "Empresa não encontrada")
    │   ├── PageHeader               name (h1), label "Ficha · Empresa | Ente público | Empresa aérea (sem CNPJ)", Cnpj meta when there is one, "Ver no grafo" only when in_graph === true
    │   ├── Badge                    "Pago por {N} pagadores" (N > 1); note when the supplier is not graph-eligible (CC-2)
    │   ├── StatTile ×3              Total recebido · Emendas · Cota parlamentar (a zero tile is hidden)
    │   ├── ChartCard                "Recebido por ano", Recharts stacked bars (all-zero series omitted)
    │   ├── Section "Cadastro na Receita Federal"   `RegistrySection` (PR B2, ADR-028; only when `profile.registry` is not null): a `<dl>` card with razão social, início de atividade, situação cadastral (Badge: Ativa = success, any other = warning), capital social, porte, natureza jurídica, atividade principal (CNAE), município-UF and Matriz/Filial, a note when the CNPJ is a branch, and the source line with the release month ("Snapshot 10/2026")
    │   ├── Section "Quadro societário (QSA)"       `PartnersSection` (only with a registry; own query `["company-partners", key, page]`, 50/page): DataTable Nome · Tipo (Pessoa física / jurídica / Sócio estrangeiro) · Qualificação · Entrada na sociedade · Documento (como publicado) + the `role="note"` "CPF parcialmente ocultado pela Receita Federal; dados do cadastro público, na forma publicada pelo próprio cadastro. Snapshot AAAA/MM." (maintainer call Q1 A); empty state "Nenhum sócio consta nos dados carregados do cadastro…". `formatPartnerDocument` shows the mask as `***.123.456-**` and returns nothing for anything that is not the mask, so a complete CPF can never reach the screen; no partner links to a person (Q2 A)
    │   └── Section "Pagadores"      DataTable (payer → person or author page; Tipo column under v2: role, author kind, or "Titular sem mandato") + Pagination, 50/page
    │
    └── GraphExplorer  /graph[/:entityId]
        ├── back link                "← Parlamentar" / "← Autor" / "← Empresa", resolved from the entity's own API
        ├── PageHeader               label "Grafo · {role | kind}"; title = real name (raw id in mono as fallback)
        ├── controls (aside)         Vizinhos slider (limit 1–50) · Tipo de ligação Select
        │                            (Todos/Emendas/Cota parlamentar) · Máximo de pagadores slider
        │                            (1–51; 51 = "Sem limite", param omitted) · zoom buttons ·
        │                            legend (Parlamentar ○, Autor coletivo ◇ (v2), Empresa/Ente □, Emendas line, Cota
        │                            parlamentar line) · CC-2 suppliers-rule caption (v2) · graph-profile note ·
        │                            counts + Badge warning "Mostrando N de M vizinhos" when truncated;
        │                            all disabled on query error
        ├── empty state (no id)      BarList (amendment) of top 15 spenders → /graph/:graph_id; v2 link toggles scope=all (benches and committees)
        └── QueryState               not-found "Entidade não encontrada"
            └── GraphCanvas          Cytoscape.js mount
                └── NodeInfoCard     click card: Emendas + Cota parlamentar totals of the shown
                                     edges, CNPJ for companies, "Ver perfil completo" link
```

Other modules: `components/ui/{button,select,slider}.tsx` (shadcn-style on Radix), `components/dashboard/MacroTimelineChart.tsx` (lazy-loaded stacked macro timeline), `components/people/{AmendmentsSection,AmendmentsChart,PeerBeeswarmChart,QuotaSection}.tsx` (shared / person-profile charts and sections), `components/amendments/AmendmentFlowChart.tsx` (3-column Money Trail Sankey), `components/ds/{TypeSelect,DataProfileNote,ExternalLink}.tsx`, `components/indicators/{MethodologyBanner,IndicatorPicker,IndicatorFilters,IndicatorScatter,IndicatorTable,DownloadButton}.tsx` (the `/indicadores` page; `IndicatorPicker.tsx` also exports `IndicatorDetail`; `DownloadButton`: a button that fetches a file, shows "Gerando arquivo…" and stays inactive meanwhile, confirms "Arquivo baixado: N linhas." or shows a Portuguese `role="alert"` error, all through an `aria-live` status region that is always in the DOM), `hooks/{useDataSource,useAmendmentSummary,useFileDownload}.ts`, `lib/{labels,dataProfile,ids,external,indicators,indicatorChart,amendmentFlow,timelineChart,peerDistribution,download}.ts` (`lib/indicators.ts`: the forbidden-term finder, URL ↔ API filter mapping, download (Excel, CSV) and LEIA-ME paths and button labels, the filters summary, row formatters; `lib/download.ts`: the download messages, the `Content-Disposition` / `X-Row-Count` parsing and `typedBlob`, which types a saved `.csv` blob `text/csv;charset=utf-8`), `constants/{years,parliament}.ts` (`parliament.ts`: party and UF options shared by Parlamentares and Indicadores), `utils/format.ts` (BRL/number/CNPJ/date formatting).

---

## API client (`api/client.ts`)

A thin `fetch` wrapper (`get<T>(path, params)`, base `VITE_API_URL` or same origin; Vite proxies `/api` to `:8000` in dev). Non-2xx throws `ApiError` (`Error` subclass with `.status: number`; message is the response body). No axios.

```typescript
api.stats.summary() / .timeline()
api.deputies.list({ party, state, limit, offset }) / .get(id) / .amendments(id, { year, type, limit, offset }) / .ceap(id, { year })   // both sources
api.people.list({ house, party, uf, limit, offset }) / .get(id) / .amendments(id, …) / .quota(id, { year }) / .peerDistribution(id, { metric, period })   // v2 only
api.authors.get(id) / .amendments(id, …)                                                                                              // v2 only
api.amendments.get(code)                                                                                                              // v2 only (ADR-023 §5)
api.suppliers.get(id) / .payers(id, { limit, offset })                                                                                // v2 only
api.indicators.catalogue() / .list(code, filters, { limit, offset }) / .readme(code, filters)                                                                   // v2 only (journalism plan A6/A7); `api.indicators.readme(code, filters)` is the LEIA-ME text; `fetchFile(path)` fetches a download (blob, server file name, `X-Row-Count`) and `fetchText(path)` a text, both used by the download button
api.meta.dataProfile()                                                                                                                // v2 only; 404 under legacy
api.graph.expand(entityId, { limit, edge_type, max_payers })   // edge_type: amendment | quota | all
api.graph.topSpenders({ year, limit, scope })
api.search(q, limit = 20)
api.companies.get(cnpj) / .payers(cnpj, { limit, offset }) / .partners(cnpj, { limit, offset })
```

Types in `api/types.ts` mirror `architecture/api_contracts.md` as one source-neutral set (legacy keys required, v2 fields optional): `StatsSummary`, `Deputy` (a Parlamentares row), `DeputyDetail` (person profile), `Amendment`/`PaginatedAmendments` (with v2 `by_year`/`by_type` and `convenio_count`), `AmendmentDetail`/`ConvenioItem`/`AmendmentBeneficiary` (`/amendments/{code}`), `DeputyCeapData` (quota), `AuthorDetail`, `SearchItem`/`SearchResponse` (`deputy`/`person`/`author`/`company`/`supplier`), `CompanyProfile` (with `in_graph: boolean | null` and `registry: RegistryCard | null`), `RegistryCard`, `Partner`/`PartnersResponse` (the Receita registry card and QSA, ADR-028), `CompanyPayer`/`CompanyPayersResponse`, `GraphNode`/`GraphEdge`, `ExpandEdge`/`ExpandResponse`, `TopSpender`/`TopSpendersResponse`, `DataProfile`, and for the indicators `IndicatorCatalogue`/`IndicatorSummary`/`IndicatorThreshold`, `IndicatorPage`/`IndicatorRow`, `IndicatorFilters` (the API's filter names) and `LegalNatureGroup`.

`DataTable` columns may carry a `render` function (a custom cell, e.g. several links or a download link); `value` still decides the empty dash and the text a reader gets. See the `DataTable` row of the component table.

---

## State management

- **Server state:** TanStack Query only. Global defaults in `main.tsx`: `staleTime: 60_000`, `retry` = one retry except for a 404 `ApiError` (never retried, so not-found renders at once). Query keys are per page, e.g. `["graphExpand", entityId, limit, edgeType, maxPayers]`, `["company", key]`, `["company-payers", key, page]`, `["company-partners", key, page]`, `["dataProfile"]` (the read-source discovery, 5-minute stale time).
- **UI state:** URL search params (graph controls, Parlamentares filters), component `useState` (pagination, tabs, selected node), `location.state` (`fromGraph`/`graphUrl` for back-navigation), and `localStorage["lastGraphUrl"]`.
- Pages that stay mounted across param changes (`PersonDetail`, `CompanyDetail`) reset pagination and filters in a `useEffect` on the id.
- No Zustand or other global store.

---

## SearchBox

`components/search/SearchBox.tsx`, mounted in the top bar (desktop) and the mobile search dialog on every page (ADR-006).

- Debounce 250 ms, minimum 2 characters, calls `api.search`.
- ARIA combobox: `role="combobox"` input, `listbox`/`option` results, `aria-activedescendant`.
- Keys: `/` focuses from anywhere, ↑/↓ move, Enter opens, Escape clears and blurs.
- Results grouped by type: **Parlamentares** (`person`, legacy `deputy`), **Autores de emendas** (`author`: bancada, comissão, relator, unresolved; v2 only; an unresolved author's subtitle is "Autor pendente de identificação", it is never under Parlamentares) and **Empresas** (`company`, `supplier`). Placeholder/aria-label "Buscar parlamentar, empresa ou CNPJ"; links via `lib/labels.ts` `searchItemHref`.
- Distinct Portuguese error state (an outage is not shown as "Nenhum resultado").

---

## Cytoscape.js integration (`GraphCanvas`)

```typescript
interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];          // ExpandEdge[] is passed in practice
  centerId?: string;
}
// forwardRef handle: { fit(), zoomIn(), zoomOut() }
```

- **URL params:** `GraphExplorer` sanitises hand-edited params before calling `/graph/expand`:
  `limit` → integer 1–50, else 10; `max_payers` → integer 1–50, else omitted; `edge_type` →
  `amendment`/`quota` (`ceap` is read as `quota`), else `all`; the API is sent `quota` (accepted under both read sources).
- **Layout:** built-in `cose` (no `cose-bilkent` plugin) with `nodeDimensionsIncludeLabels: true`.
- **Style from tokens:** the stylesheet is built from `cssVar()` and re-applied on the window
  `themechange` event. Nodes: `surface` fill, 2px `ink` border; parliamentarians (`person`, legacy `deputy`) are circles,
  collective authors diamonds (dashed outline for an unresolved author, which is not a person),
  companies/entes rounded squares (shape, not colour, tells types apart). Centre node: `ink` fill
  with a 4px `indicator` ring (the Indicator mark's stand-in; Cytoscape has no inner dot).
  `sent_amendment` edges use `amendment`, `paid_via_quota` (legacy `paid_via_ceap`) edges `ceap`.
- **Edge width:** log-scaled 1–5 px from `value_brl` (falls back to legacy `amount_brl`).
- **Labels:** `ink` text on a `surface` background (opacity 0.85, 2px padding), kept at a constant
  on-screen size across zoom. Candidates are the centre node and the 8 highest-value neighbours
  (all nodes at zoom ≥ 1.3 or when the graph has ≤ 15 nodes); they are placed greedily in priority
  order and a label that would collide with a placed one, or be cut off at the canvas edge, stays
  hidden. Hover reveals any label.
- **Interactions:** edge hover tooltip (compact BRL + "N lançamentos"), node hover dims
  non-neighbours, node tap opens `NodeInfoCard`.
- **Test hook:** with `?e2e=1` the instance is exposed as `window.__cy` for the label-overlap gate.
- `components/ui/slider.tsx` forwards `aria-label`/`aria-valuetext` to the Radix thumb (the
  element with `role="slider"`).

`NodeInfoCard` (tokens only) sums `value_brl ?? amount_brl` over the node's `sent_amendment` edges
("Emendas") and `paid_via_quota`/`paid_via_ceap` edges ("Cota parlamentar") among the edges shown,
labels the node by kind (Deputado(a) federal / Senador(a) from the mandate role, bancada/comissão/relator,
"Autor pendente de identificação", Empresa/Ente), shows the party (people) or CNPJ via `Cnpj`
(companies), and links "Ver perfil completo" (`lib/labels.ts` `graphNodeHref`: `/people/:id`,
`/authors/:id`, `/companies/:cnpj`, `/suppliers/:id`, legacy `/deputies/:id`) with
`{ fromGraph, graphUrl }` router state.

---

## Design system (ADR-016)

Dev-only catalogue route `/__ds` (registered in `main.tsx` only when `import.meta.env.DEV`) renders
`src/dev/DsGallery.tsx`, which composes `BasicsGallery` and `DataGallery`.

### Tokens and themes

Source of truth: `frontend/src/index.css` (tokens + Tailwind v4 `@theme inline` mapping) and `frontend/src/theme/theme.ts`. Identity: ADR-016 ("Arquivo"). Fonts (Google Fonts, `index.html`): Atkinson Hyperlegible (`font-sans`, body), Newsreader (`font-display`, titles), JetBrains Mono (`font-mono`, labels/numbers).

| Token | Class suffix | Light | Dark | Use |
| --- | --- | --- | --- | --- |
| `--ground` | `bg-ground` | `#F3F2EE` | `#111315` | page background |
| `--surface` | `bg-surface` | `#FFFFFF` | `#1A1D20` | cards, panels |
| `--ink` | `text-ink` | `#202326` | `#E7E6E1` | primary text |
| `--muted-foreground` | `text-muted-foreground` | `#585D61` | `#A2A6A9` | secondary text (the spec's `muted`) |
| `--rule` | `border-rule` | `#D9D8D1` | `#2E3236` | borders, dividers |
| `--amendment` | `text-/bg-amendment` | `#1D5266` | `#8AC2D5` | amendment money and edges, focus ring |
| `--ceap` | `text-/bg-ceap` | `#8E4A1E` | `#E39C69` | CEAP money and edges |
| `--indicator` / `--on-indicator` | `bg-indicator` / `text-on-indicator` | `#F7DF45` / `#202326` | `#E9CF31` / `#111315` | highlighter; only `ds/Indicator`, `ds/Logo`, `shell/TopBar`, `graph/GraphCanvas` |
| `--success` `--warning` `--danger` | `text-success` ... | `#2E6B3F` `#8A5A00` `#B42318` | `#7CC79A` `#E3B341` `#F08A7E` | status |
| `--chart-1` .. `--chart-6` | `bg-chart-1` ... | `#1D5266` `#8E4A1E` `#1F6E58` `#4A4E8A` `#7D3C63` `#6E5B24` | `#8AC2D5` `#E39C69` `#6ED3B4` `#A7ABEA` `#DDA0C4` `#D6C073` | chart series (≥4.5:1) |
| `--chart-neutral` | `bg-chart-neutral` | `#7D8288` | `#6C7175` | intermediaries, baselines (≥3:1) |

Derived: `--amendment-soft` / `--ceap-soft` (`bg-amendment-soft`, `bg-ceap-soft`) are 15% mixes of the accent into `--surface`. shadcn names (`bg-background`, `text-foreground`, `bg-primary`, `border-border`, `ring-ring`, ...) are aliases of these tokens; shadcn `--muted` is a subtle background (= ground). Radius base is 6px.

Type utilities (`@utility` in `index.css`): `text-page-title`, `text-section-title`, `text-label`, `text-body`, `text-caption`.

Theme mechanism: the dark palette applies under `[data-theme="dark"]` on `<html>`; the Tailwind `dark:` variant is bound to the same attribute. An inline script in `index.html` sets `data-theme` before first paint from `localStorage["theme"]` (`"light"`/`"dark"`), else from `prefers-color-scheme`. A CSS `@media (prefers-color-scheme: dark)` block covers the no-JS case. `theme.ts` exports `Theme`, `currentTheme()`, `setTheme(t)` (persists + applies + dispatches window event `"themechange"`), `useTheme()` (returns `[theme, setTheme]`, follows OS changes while the user has not chosen), and `cssVar(name)` (resolved `--name`, for canvas/Cytoscape code).

Contrast gate: `frontend/tests/unit/tokens.spec.ts` parses both palettes from `index.css` and requires >= 4.5:1 for each text token and chart series token (`--chart-1`..`--chart-6`) on ground and surface, >= 3:1 for `--chart-neutral`, and `on-indicator` on `indicator`.

### App shell

`AppShell` (`src/components/shell/AppShell.tsx`) wraps every route (mounted in `main.tsx`). Layout: skip link ("Pular para o conteúdo") →
`TopBar` → optional back-to-graph link → `<main id="conteudo">` → `Footer`.

- **Breakpoint 1024px (`lg`).** At ≥1024px the `TopBar` shows the `Logo`, a `nav` labelled
  "Principal" (Painel, Parlamentares — "Deputados" under legacy —, Empresas, Grafo), the `SearchBox` and the `ThemeToggle`. Below
  1024px these collapse into `MobileNav` (`MobileNav.tsx`): two Radix `Dialog`s — "Buscar" (top
  sheet with an autofocused `SearchBox`, closes on navigation via `onNavigate`) and "Abrir menu"
  (right drawer titled "Menu" with the links and the `ThemeToggle`). Touch targets are 44px.
- **Active link** uses the highlighter (`bg-indicator text-on-indicator`, only allowed in
  `TopBar.tsx`) plus `aria-current="page"`. The "Grafo" link targets `localStorage.lastGraphUrl`
  (fallback `/graph`). "Empresas" points to `/companies`, which routes to the `CompaniesIndex` placeholder (ranking *planned*).
- **Back-to-graph context.** When router `location.state` carries `{ fromGraph, graphUrl }`, the
  shell renders "← Voltar ao grafo" linking to `graphUrl` in the top bar (not as a footer).
- **Footer** states "Projeto independente e não oficial · dados públicos" and the sources
  (Câmara dos Deputados, Senado Federal, Portal da Transparência).
- **`ds/Logo`** (bracket mark on a highlighter bar + wordmark, links to `/`) and **`ds/ThemeToggle`**
  (`aria-label` "Alternar tema", `aria-pressed` when dark, via `useTheme`).
- **`SearchBox`** props: `{ autoFocus?, onNavigate? }`; dropdown width `min(32rem, 100vw − 2rem)`;
  the "Nenhum resultado" message renders outside the `listbox`.
- Gate: `tests/gates/shell.spec.ts` (no horizontal scroll, nav at every width, theme persists,
  footer, search) runs in the six `gates-*` projects.

### ds components — basics

All in `frontend/src/components/ds/` (no barrel; import each file). Live gallery: `/__ds` (dev only), spec `tests/gates/ds-basics.spec.ts`.

- `Money` — `{value, mode?: "compact"|"full"}`; mono tabular pt-BR currency (`R$ 50,8 mi` / `R$ 50.805.178`). Use for every monetary figure.
- `Cnpj` — `{value}`; mono, formatted `00.000.000/0000-00`.
- `Badge` — `{variant?: neutral|amendment|ceap|success|warning|danger}`; small bordered label (cva). Color never encodes a party.
- `Avatar` — `{name, src?, size?: sm|md|lg, decorative?}`; the official photo of a parliamentarian with an initials fallback (ADR-025, [Official photos](#official-photos)). Its own module `ds/Avatar.tsx`; helpers `initialsOf` / `officialPhotoSrc` in `lib/photo.ts`.
- `PageHeader` — `{label, title, meta?, actions?, media?}`; `media` (a `lg` `Avatar`) sits left of the label and title, bottom-aligned on the rule; renders the page's `<h1>` (a page-level `QueryState` not-found state renders its own `<h1>` instead; nested queries use `notFoundLevel="section"`).
- `StatTile` — `{label, value, note?, tone?: amendment|ceap|neutral}`; headline number card (note element has `data-slot="stat-note"` for visual testing).
- `Section` — `{title, actions?, id?}`; renders `<h2>`, labelled region only when `id` is given.
- `ExternalLink` — `{href, variant?: inline|button, children}`; the one place an external `href` is written: an `<a target="_blank" rel="noopener noreferrer">` with an icon and a visually hidden "(abre em nova aba)". It renders **nothing** unless the URL is `https` on a host of the allow-list `lib/external.ts` (`portaldatransparencia.gov.br`, `discricionarias.transferegov.sistema.gov.br`; no sub-domain, no credentials), so a wrong URL in an API answer shows no link. The anchor is `relative` so the hidden hint cannot escape a scrolling table and widen the page at phone width. The backend builds every URL (`queries/external_links.py`, its `ALLOWED_HOSTS` is the twin of this list); these links are for humans and nothing fetches them (the Portal answers 405 to non-browser clients and sits behind a human check).
- `Indicator` — `{label, highlight, methodHref}` + children; the only consumer of the highlighter token; always links to the method page. Statistical fact, never an accusation.
- `NotFoundState` (`ds/NotFoundState.tsx`) — `{title, links?, level?}`; the not-found heading + recovery links `QueryState` renders for a 404, also used directly for ids that can never exist.
- `QueryState` — `{query: UseQueryResult<T>, notFoundTitle, notFoundLinks?, notFoundLevel?: "page"|"section", isEmpty?, emptyMessage?, skeleton?}` + render-prop children; pending skeleton, `ApiError` 404 shows a not-found `<h1>` (or `<h2>` if `notFoundLevel="section"`), any other error shows an alert with "Tentar novamente" (refetch), empty message, else data.
- `chartTooltipProps()` (exported from `ChartCard.tsx`) — token-themed Recharts `<Tooltip>` props (surface/rule/ink, full-BRL formatter); spread it into every chart tooltip.
- `Pagination` — `{page (0-based), pageCount, onPageChange}`; prev/next 44px buttons with "Página N de M" (aria-live); renders nothing when `pageCount <= 1`.

### ds components — data

Source: `frontend/src/components/ds/`. Showcased at `/__ds` (dev only) by `src/dev/gallery/DataGallery.tsx`; gate: `tests/gates/ds-data.spec.ts`.

| Component | Contract |
|---|---|
| `DataTable<T>` | `caption` (sr-only), `columns: Column<T>[]` (`kind`: text / number / money / cnpj / link / external; a link column renders plain text when `href` is missing or returns an empty string; an `external` column takes the URL as its value and `linkLabel` as visible text, and shows an em dash for a null or non-allow-listed URL; an optional `leading(row)` node, e.g. an `Avatar`, is rendered before the value; an optional `render(row)` replaces the cell's content — several links, a download link — while `value` still decides the empty dash), `rows`, `rowKey`. Money and number columns are right-aligned `font-mono tabular-nums`; formatting via `@/utils/format`; null or empty value renders an em dash. The scroll wrapper is a focusable `role="region"` labelled with the caption so horizontal scrolling is keyboard reachable. |
| `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` | Radix Tabs, styled with tokens; triggers are at least 44px tall. |
| `TypeSelect` | Labelled select over `{value, label}` options (amendment type filter); `undefined` = all (`allLabel`, default "Todos os tipos"). |
| `DataProfileNote` | Caption derived from the data profile (`scope="data"`: period loaded + partial-data warning; `scope="graph"`: the graph year-window caption from `graph_window_years` — "O grafo mostra apenas o ano de 2025…" — then the graph profile note); renders nothing under legacy. |
| `YearSelect` | Labelled select (`label` is the accessible name) over `years`; `undefined` value means all years (`allLabel`, default "Todos os anos"). Built on `components/ui/select`. |
| `BarList` | Horizontal bars for categories; `tone` is `amendment` or `ceap`; long labels wrap as text (never truncated) and optionally link via `href`, with an optional `leading` node (an `Avatar`) before the label; `format` renders the value (default `formatCurrency`). |
| `ChartCard` | Card with tabs "Gráfico" / "Tabela" / "Fontes" so every chart has an accessible table and its sources. |
| `chartColors()` | Exported by `ChartCard.tsx`; resolves token colors (amendment, ceap, ink, muted, rule, chart1..chart6, chartNeutral) for chart props. Call during render in a component that calls `useTheme()` so colors refresh on theme change. |

No barrel file: import each component from its own module.

### Official photos

(ADR-025; the API side is [`api_contracts.md` § Official photos](api_contracts.md#official-photos-photo_url).)
The owner asked for the official photos of deputies and senators, "placed where they genuinely help".
A photo earns its place where a reader has to **recognise or tell apart people**; it is left out where it
would only add weight. Decisions:

| Place | Photo? | Size and shape | Why |
|---|---|---|---|
| Person page header (`PersonDetail`) | **Yes** | `lg`: 96×128 px portrait (72×96 below 640 px), left of the label and title, bottom-aligned on the header rule | The one page about one person: the portrait is the identity of the page. It is the only non-decorative image (alt text below). |
| Parlamentares list (`People`) | **Yes** | `sm`: 32 px square beside the name in the first column | 513 + 81 near-identical rows; a face is the fastest way to find a person you know. Rows stay ~44 px (the touch-target height already used). |
| Search results (`SearchBox`) | **Yes**, people only | `sm` before the name | Disambiguates homonyms ("Silva", "Carlos") at the moment of choosing. Authors and companies get no avatar, and the groups are separate, so names stay aligned inside each group. |
| Dashboard ranking "Quem mais enviou emendas" (`BarList`) | **Yes**, people only | `sm` before the label | The ranking is a list of people; a recognisable face makes it scannable. Collective authors (`scope=all`) get none. |
| Company payers table (`CompanyDetail`) | **Yes**, person payers | `sm` before the name; non-person payers keep a blank 32 px slot so names stay aligned | Shows at a glance which parlamentarians share a supplier. |
| Graph node card (`NodeInfoCard`) | **Yes**, person nodes | `md`: 48 px square beside the name | The card is the "who is this node" answer for one selected node. |
| Graph canvas nodes | **No** | — | Hundreds of third-party image requests per graph and portraits competing with labels and edges; recognition happens in the card. |
| Mandates, amendments, quota tables, company page header, authors | **No** | — | Not about recognising a person, or not a person. |

`Avatar` (`ds/Avatar.tsx`) is the single way to render a photo; no page has a one-off `<img>`.

- **Shape and style (Arquivo):** square with `rounded-sm` and a 1 px `rule` border, `object-cover object-top` so
  the crop keeps the face; the 3:4 official portrait is used only at `lg`. No colour ring and no party colour
  (colour never encodes a party).
- **Fallback:** initials (first and last significant word, "da/de/do/dos/das/e" skipped) in mono on `ground`,
  rendered **underneath** the photo at the same fixed box. So there is no layout shift while the photo loads,
  and no URL, a 404, a blocked request or a host that is not an official `.leg.br` https one (`officialPhotoSrc`)
  simply leaves the initials; a failed image is unmounted (no broken-image icon).
- **Loading:** `loading="lazy"`, `decoding="async"`, explicit `width`/`height`, `referrerpolicy="no-referrer"`
  (the houses' servers learn nothing about which page the reader is on). Nothing is cached or proxied by
  Cotagraph.
- **Alt text (pt-BR):** in a list, table row, search option, ranking row or node card the name is right
  beside the photo, so the avatar is `aria-hidden` (`decorative`) and the `<img>` has `alt=""`. In the page
  header the avatar is `role="img"` labelled "Foto oficial de {nome}", or "Sem foto oficial de {nome}" when it
  shows initials.
- **Mobile:** sizes are fixed boxes (header 72×96 on phones), tables keep their horizontal-scroll region,
  search options keep `truncate` on the text column (`min-w-0`), so no placement widens a 360 px viewport
  (layout-bounds gate).
- **Tests:** unit `tests/unit/photo.spec.ts`; gates `tests/gates/ds-basics.spec.ts` (the Avatar states in the
  `/__ds` gallery) and `tests/gates/photos.spec.ts` (every placement, in all six viewport/scheme projects).
  Browser tests never reach the houses' servers: `tests/helpers/photos.ts` injects `photo_url` into the real
  responses and answers every `*.leg.br` request itself (a grey PNG, or a 404 for the "removed photo" case),
  including in the Docker visual baselines.

### UX gates

Every migrated page must pass the UX gates (axe, layout lint, graph labels) in all six viewports and colour schemes. The implementation details of what these helpers check and exclude are documented in [Testing Strategy — TDD + BDD](../process/testing_strategy.md#frontend-ux-gates).

---

## Key libraries (`frontend/package.json`)

| Library | Version | Purpose |
| --- | --- | --- |
| `react` / `react-dom` | ^19.1 | UI framework |
| `vite` | ^6.3 | Dev server + build (`tsc --noEmit && vite build`) |
| `typescript` | ^5.8 | Type safety |
| `react-router-dom` | ^7.5 | Routing |
| `@tanstack/react-query` | ^5.74 | Server state + caching |
| `cytoscape` | ^3.31 | Graph rendering |
| `recharts` | ^3.8 | Bar charts |
| `d3-sankey` / `d3-scale` / `d3-array` | ^0.12 / ^4.0 / ^3.2 | Sankey layout & scales for SVG charts |
| `tailwindcss` (+ `@tailwindcss/vite`) | ^4.2 | Styling |
| `@radix-ui/react-select`, `-slider`, `-slot`, `-dialog`, `-tabs` | — | UI primitives |
| `lucide-react` | — | Icons |
| `@playwright/test` (dev) | ^1.62 | Acceptance tests (`frontend/tests/missions.spec.ts`) |

Not used (previously planned): Zustand, axios, `cytoscape-cose-bilkent`, `react-i18next`, vitest.
