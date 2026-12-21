---
id: data-indicators-methodology
title: "Indicators Methodology — Concentration, Recurrence, Recent Start of Activity and Shared Partners"
type: data
status: current
tags: [indicators, methodology, thresholds, wording, disclaimer, legal-nature, materialized-views]
related: [architecture/adr/ADR-024-concentration-indicators, architecture/adr/ADR-031-shared-partner-indicator, architecture/adr/ADR-026-indicator-downloads-clean-csv-and-readme, architecture/adr/ADR-027-indicator-excel-downloads, architecture/adr/ADR-021-amendment-authors-person-house, architecture/adr/ADR-022-v2-switch-over-and-graph-projection, data/data_dictionary, architecture/database_schema, architecture/adr/ADR-028-rfb-registry-enrichment-and-qsa-privacy]
created: 2026-11-10
updated: 2026-11-28
summary: "The one home of the nine indicators (seven of concentration and recurrence, one of recent start of activity, one of a partner shared by entities paid by the same parliamentarian): public pt-BR titles, grain, exact rules and thresholds (the constants of migrations 016, 019 and 022), what is excluded and why, the legal-nature groups, the forbidden/preferred wording table and the mandatory disclaimer text. The API and the downloads (A6, built; ADR-026 CSV rework; ADR-027 Excel downloads) and the `/indicadores` page (A7, built) mirror this file."
---

# Indicators Methodology

Decision records: `architecture/adr/ADR-024-concentration-indicators.md`, `ADR-031-shared-partner-indicator.md` (indicator
`dirigente_comum`) and, for the downloads, `ADR-026-indicator-downloads-clean-csv-and-readme.md` and `ADR-027-indicator-excel-downloads.md`. The views are built by migrations
016, 019 and 022 and refreshed by `pipelines/v2_read_model.py` (`etl_pipeline.md`, "read model refresh"); columns are in
`data_dictionary.md` § 12. **Built:** the seven concentration and recurrence views (PR A5), the API and the CSV and Excel exports (PR A6, ADR-026, ADR-027; "API and exports" below), the
`/indicadores` page (PR A7, "The page" below) and indicator `inicio_recente`, "início de atividade recente" (PR B3, migration 019;
it reads the Receita Federal registry of ADR-028) and indicator `dirigente_comum`, "sócio ou dirigente comum a entidades pagas pelo
mesmo parlamentar" (migration 022, ADR-031; it reads the QSA of ADR-028). **Planned, not built:** nothing in this file.

An indicator is a **statistical pattern in public data, not an accusation**: a concentration, an overlap or
a recurrence of payments is not, by itself, an irregularity (the same supplier can win a competitive
process; a municipality can legitimately depend on one committee).

## Common rules

- **Money** is signed (refunds and estornos netted), in BRL, from `amendment_payment.value_brl` (CGU) and
  `quota_expense.net_brl` (Câmara CEAP, Senado CEAPS, líquido). Years are **payment** years
  (`payment_month`, or the expense `year`). Whatever 2020–2026 data is loaded is what is measured.
- **Payer** = a person (one person across the two houses and across all that person's authors counts once)
  or a collective author (`bancada`, `comissao`, `relator`). `person_unresolved` and `unknown` authors are
  never a payer and are never named (ADR-021 §1).
- **Excluded everywhere:** `individual_aggregate` (masked individuals), `unidentified` beneficiaries and
  Banco do Brasil `00000000000191` (the payment intermediary): `supplier_graph_eligible(kind, cnpj)`. Quota
  rows without a mandate (leadership labels) are not parliamentarians. The refresh fails (rolls back) if a
  row would name an ineligible supplier.
- **Shares** use the whole amendment money of the supplier (or person) in the year as the denominator,
  including money from excluded authors or to excluded beneficiaries; the exclusions decide only who may be
  named and ranked.
- **Labels of a person row** (`party`, `uf`, `house`) come from the person's latest mandate
  (`person_current_mandate`, like the Parlamentares list), except `fora_da_uf`, whose UF is the one of the
  mandate of the amendment (ADR-021 §2).
- **`rank`** orders by the view's money measure, descending, within the year (overall for views without a
  year). **`row_key`** is a stable, URL-safe key, unique per view (`supplier_<id>.<year>`, `person_<id>.<year>`,
  `person_<id>.supplier_<id>.<year>`, `<person_|author_><id>.supplier_<id>`, `supplier_<id>`).
- **Thresholds are constants** in the view definitions and are shown with each indicator; changing one is a
  new migration and an edit here (ADR-024 §4). They were validated on the 2025 data of the exploration.

## The indicators

| Code | Title (pt-BR) | Grain | Rule | Ranked by |
| --- | --- | --- | --- | --- |
| `sobreposicao` | Fornecedor pago por emendas e pela cota parlamentar | supplier (all years) | `kind = company`; amendment money ≥ R$ 5.000 **and** quota money ≥ R$ 5.000; at most 5 distinct quota payers | total money |
| `autor_unico` | Fornecedor com pagamentos concentrados em único autor | supplier × year | for-profit nature; amendment money of the year ≥ R$ 500.000; the top **person** author holds ≥ 80 % | top author's money |
| `concentracao_autor` | Parlamentar com orçamento concentrado em um beneficiário | person × year | the person's amendment money of the year ≥ R$ 5.000.000; the top (ranked) beneficiary holds ≥ 50 % | top beneficiary's money |
| `concentracao_coletiva` | Ente público financiado majoritariamente por um autor coletivo | supplier × year | `kind = public_entity`; amendment money of the year ≥ R$ 5.000.000; the top **collective** author holds ≥ 80 % | top author's money |
| `cota_compartilhada` | Fornecedor da cota compartilhado por parlamentares da mesma UF nas duas Casas | supplier × year | `kind = company`; 2 or 3 parliamentarians (positive net in the year) of **one UF**, **both houses** present; quota money of the year ≥ R$ 100.000 | total quota money |
| `fora_da_uf` | Empresa beneficiária fora da UF do mandato do autor | person × supplier × year | for-profit nature; beneficiary UF ≠ UF of the author's mandate of the amendment; money outside the UF ≥ R$ 100.000 | money outside the UF |
| `recorrencia` | Par autor–beneficiário recorrente em vários anos | payer × supplier (all years) | a payer (person or collective author) pays a ranked beneficiary in ≥ 3 distinct years (net positive) and ≥ R$ 500.000 in all | total money |
| `inicio_recente` | Fornecedor com início de atividade recente | supplier (all years) | for-profit company with a registry opening date; its first amendment or quota payment month begins at most 365 days after the opening date; the payments within those 365 days add up to ≥ R$ 80.000 | money within 365 days |
| `dirigente_comum` | Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar | person × set of entities (all years) | a natural person of the QSA (normalised name + the Receita's masked document) is in the QSA of ≥ 2 distinct CNPJ roots paid by the same person; pairs collapse into groups (person + exact set of entities); groups of one business group (R1) or with a federated or philanthropic network anchor (R2) are excluded; at least one shared partner entered every entity's QSA by the month of the person's first payment to it (timeline gate) | money the person paid the entities |

Exploration signal ↔ code: S1 `sobreposicao`, S2 `autor_unico`, S3a `concentracao_autor`, S3b
`concentracao_coletiva`, S4 `cota_compartilhada`, S5 `inicio_recente`, S6 `fora_da_uf`, S7 `recorrencia`. S5 shipped
only once the registry had real opening dates (PR B3): a CNPJ-prefix proxy is not an opening date. `dirigente_comum` is
the first indicator from the pilot of 2026-11-20, built from it (query Q9 plus the rules R1, R2 and the timeline
gate) after the maintainer approved it on 2026-11-28.

### `inicio_recente` in detail

The exact rule (migration 019), in the order the view applies it:

1. **Who.** A supplier of `kind = company`, graph-eligible (the common exclusions), present in the Receita Federal registry
   (`supplier_registry`, ADR-028) with an `opening_date` (`data_inicio_atividade` of the establishment the registry keeps for the
   supplier). The legal-nature group must be `for_profit`: the CGU nature of the supplier when it has one, otherwise the registry's
   nature (quota-only suppliers carry no CGU nature; `supplier.legal_nature` itself is never changed by the registry).
2. **First payment.** The first amendment or quota payment of the supplier among everything loaded (any year). Payments are monthly
   facts, so a payment is dated by the first day of its month (`first_payment_month`). That month must begin **on or after the
   opening month** and **at most 365 days after `opening_date`**. `days_to_first_payment` is that day minus the opening date
   (zero for a payment in the opening month). A supplier whose first loaded payment comes **before** its opening month is not
   listed: the opening date cannot describe it (a re-registered or reused CNPJ).
3. **Money.** The signed BRL of the supplier's payments (amendment payments plus net quota expenses) whose month begins at most
   365 days after the opening date. The total must be **≥ R$ 80.000**; `amendment_brl` and `quota_brl` split it. Later payments
   are not part of the row.
4. **Payers.** `payer_count` counts the distinct payers inside that window with the common payer rule: persons (once across
   houses and across amendment and quota money) and collective authors; unresolved or unknown authors and quota rows without a
   mandate are never a payer.

Reading the row: a company opened shortly before its first public payment is a statistical pattern, not a finding; many legitimate
firms are created to serve a new contract, a new municipality or a spin-off. The registry date is the one the Receita publishes
and is only as complete as the snapshot loaded (`supplier_registry.snapshot`); a supplier absent from the registry is never listed.
Thresholds (365 days, R$ 80.000) are constants of migration 019, validated on the exploration, and shown with the indicator.

### `dirigente_comum` in detail

The exact rule (migration 022, ADR-031), in the order the view applies it:

1. **Paid.** A person author (deputy or senator; one person across the two houses and across all that person's authors counts
   once) paid a graph-eligible supplier with a CNPJ a **positive net** amount over all loaded years. The first payment month is the
   first month with a positive payment. Collective, unresolved and unknown authors are never the parliamentarian of a row.
2. **Shared partner.** A natural person of the QSA (`supplier_partner`, `partner_kind = natural_person`) is keyed by the
   normalised name **and** the masked document the Receita publishes (`***123456**`); a partner without a document is never
   matched, and the same name with other digits is another person. A **pair** is such a partner and a parliamentarian who paid
   at least two of the partner's entities with **distinct CNPJ roots** (two establishments of one root are one company). This
   matches a QSA member only to the same QSA member of another company: it never links a partner to a parliamentarian or to any
   other person (ADR-028 §7).
3. **Groups.** Pairs collapse into groups: the parliamentarian plus the **exact set** of entities. A set with three shared
   partners is one group, not three; a partner in three of the entities and another in two of them make two groups.
4. **R1, same group (excluded).** Every CNPJ root of the set is tied to another root of the set, by the **same name stem** (the
   first word of the registry legal name after generic words such as INSTITUTO, ASSOCIACAO, FUNDACAO, COOPERATIVA, HOSPITAL,
   COMERCIO, EMPRESA, CONCESSIONARIA, POSTO, AUTO, SANTA, SAO, ENGENHARIA, ESPORTE and the articles, with ≥ 4 letters; or the same
   first two words with ≥ 6 characters) or by a **common legal-entity partner** (the two roots share a legal-entity partner root,
   or one root is a partner of the other). A set with one untied root stays.
5. **R2, federated or philanthropic network (excluded).** One entity's registry legal name (accent-free) is a network anchor:
   APAE ("pais e amigos dos excepcionais"), Pestalozzi, Santa Casa, irmandade, misericórdia, hospital, maternidade, beneficente,
   a university or support foundation (universitária; fundação … apoio, pesquisa, ensino, extensão), a federation,
   confederation, union, municipal association or consortium, or a union or central of cooperatives. Their directors usually sit on
   several units of the same network.
6. **Timeline gate.** A pair passes when the partner's earliest QSA entry date in **every** entity of the set is before the end of
   the month of the parliamentarian's first payment to that entity (an entry in the payment month passes). A group is listed when at
   least one pair passes; `partner_count` is the number of pairs that pass.

Attributes of a row, each entity in the order of the parliamentarian's money (`entities`, the first is the row's `supplier`):

- **Money** (`paid_brl`): the parliamentarian's signed payments to the entity in every loaded year; `total_brl` is their sum and the
  measure the list is ranked by and `min_brl` filters.
- **Concentration** (`share_pct` of each entity): that money over all the amendment money the entity received in the loaded years,
  every author included (the common share rule); the row's `share_pct` is the smallest of the set.
- **Payment path** (`payment_path`): `convenio` when an amendment of the parliamentarian has a convênio whose convenente is the
  entity (`amendment_convenio.convenente_supplier_id`, ADR-023: the amendment names the entity), otherwise `direto` (a federal body
  paid its own supplier, in general chosen by that body's procurement, not by the parliamentarian). The row is `convenio`,
  `direto` or `misto`. A convenente is linked only by the ADR-023 exact-name rule, so an unlinked convênio reads as `direto`.
- Legal-nature group and UF of each entity; the row's `legal_nature_group` and `supplier_uf` are the lead entity's, and the
  legal-nature filter matches **any** entity of the set (`legal_nature_groups`). `years` are the payment years of the set.

Reading the row: a partner shared by entities paid by the same parliamentarian is a **vínculo cadastral** in a public registry, not an
established identity and not a finding. For a direct payment to a company the default explanation is procurement by the federal body
(the concentration does not show who chose the supplier); a convênio is the case where the amendment itself names the entity. The QSA
has **no history**: `entry_date` is the current entry of a partner who is still listed, so a failed gate means the current QSA does not
show the partner at the payment date, not that the partner was absent, and a partner who left before the snapshot is invisible. R1 and
R2 read names: they miss groups and networks whose names share no stem or anchor word (a thematic network named "Centro Nacional…") and
remove some distinct institutions of one city. No money threshold: small sets are ranked last and `min_brl` hides them.

Validated on the maintainer's data (Receita snapshot 2026-11, 2026-11-28): at the pilot's grain (one row per author) the rules reproduce the
pilot exactly — 938 pairs in 590 groups, R1 removes 204 groups (382 pairs), R2 36 (36), 350 groups (520 pairs) remain and 261 pairs of
113 authors pass the timeline gate. At the person grain of the view: **191 groups, 113 parliamentarians, 261 passing pairs**, 7 groups
paid only through convênios and 30 with every entity ≥ 80 % concentrated in the parliamentarian.

Differences from the exploration prototypes (all deliberate): per-year grains for S2/S3/S4/S6 (the
prototypes ran on 2025 only); `person_unresolved` authors are not named (ADR-021 §1); a person with a
deputy and a senator author counts once; the quota side of S4 nets refunds per person and year (a person
with a non-positive net is not a payer); S1's payer count is the distinct payers of the quota side
(persons and leadership labels), so it can exceed the prototype's person-only count.

## API and exports

Contract: `architecture/api_contracts.md`. The registry in `backend/app/queries/indicators.py` mirrors this
file (a backend test compares titles, the disclaimer verbatim and every money and percentage threshold of the
rule column; it needs `./docs` mounted into the backend container, as `docker-compose.yml` does). Details
that belong with the rules:

- **Filters.** `legal_nature_group`, `year` (a payment year; for the four views that span all years, any year of
  the span) and `uf` apply to every indicator; `house`, `party` and `author_kind` apply only where the view
  has the attribute (`author_kind` is `person` for the person-grain views). `uf` is the UF of the author side
  (`author_uf`), the supplier's UF for `sobreposicao` and `inicio_recente`, which have no author side (for
  `inicio_recente` the supplier's UF is the CGU one, else the registry's). `min_brl` filters the money
  the list is ranked by (the "Ranked by" column). A filter an indicator does not have is rejected (HTTP 422),
  never answered with an empty list.
- **Evidence of a row** is the set of payments the view summed for it: `sobreposicao` every amendment payment and
  quota expense of the supplier; `autor_unico` and `concentracao_coletiva` the supplier's payments in the year
  from every author; `concentracao_autor` all payments of the person's authors in the year (the denominator, so
  the top beneficiary and the rest); `cota_compartilhada` the quota expenses of the cluster's parliamentarians
  at the supplier in the year; `fora_da_uf` the person's payments to the supplier in the year whose mandate UF
  differs from the supplier's; `recorrencia` the payer's payments to the supplier in every year; `inicio_recente` the supplier's amendment payments and quota
  expenses whose month begins within 365 days of the opening date (the window of the rule); `dirigente_comum` every payment of the
  parliamentarian's authors to every entity of the set, in every year (the convênios column shows each amendment's convênios). Their money adds
  up to the row's `total_brl`.
- **What an evidence row may not name.** Payments inside a total that the indicator excludes from naming keep
  their amount and source line but carry a neutral label and no identifier: unresolved or unknown author
  ("Autor não identificado", no SIOP code), masked individual aggregate ("Pessoas físicas (agregado)"),
  unidentified beneficiary ("Beneficiário não identificado"), the payment intermediary ("Intermediário de
  pagamento").
- **Downloads (ADR-026, ADR-027).** Each CSV is a pure table: header on line 1, Portuguese per-indicator columns, translated
  enums, spreadsheet-safe identifiers (CNPJ `00.000.000/0000-00`, amendment code `2020-3927-0001`), dates `dd/mm/aaaa`,
  months `mm/aaaa`, year lists `2020, 2021`; no internal id appears as a column. What used to be the `# ` comment lines
  — the indicator, rule, thresholds, filters, the live partitions and load dates of each source it draws on
  (`dataset_partition`) and the disclaimer above, verbatim — is the **LEIA-ME** text next to it (`leia-me.txt`,
  same filters), also readable on the page. Each table is also an **Excel workbook** (ADR-027): sheet "Dados" is the CSV table
  with typed cells (money and percentages as numbers, dates as dates, CNPJ and amendment codes as text; bold frozen header,
  autofilter) and sheet "Sobre este arquivo" is the LEIA-ME, so the disclaimer travels inside the file.

## The page (`/indicadores`)

Built in PR A7 (`pages/Indicators.tsx`, `components/indicators/`; component tree in
`architecture/frontend_components.md`). What belongs with the rules:

- **The disclaimer is part of the page.** The full text above is rendered at the top, outside any query (it shows even
  when the API is down), with no control to close, collapse or hide it; each indicator's detail repeats its clause and
  every CSV's LEIA-ME and every Excel file's second sheet start the provenance with it. `DISCLAIMER_PT` in `frontend/src/lib/labels.ts` is this file's text, verbatim,
  as is the backend registry's (verified by `backend/tests/test_indicators_api.py`).
- **Cards and detail.** One card per indicator (grain, public title, the one-sentence rule, row count); the selected one
  (URL parameter `i`) shows every threshold and what the rows are "Ordenado por". Titles, formulas and thresholds come
  from `GET /indicators`, never from a copy in the frontend.
- **Filters** are exactly the `filters[]` the catalogue lists for the indicator, kept in the URL so a filtered list is a
  link: `natureza` (`legal_nature_group`), `autor` (`author_kind`; offered only where an indicator has more than one
  kind), `casa`, `uf`, `partido`, `ano` (years of the loaded data of the indicator's sources, from the data profile) and
  `min` ("Valor mínimo (R$)", the ranked measure). A parameter an indicator lacks or whose value is invalid is dropped, not
  sent.
- **Labels of the legal-nature filter:** `for_profit` "Empresas (fins lucrativos)", `nonprofit` "Entidades sem fins
  lucrativos", `public` "Entes públicos", `unknown` "Outras naturezas ou não informada" (ADR-024 §6: `unknown` is "not
  classified as one of the three groups", not only "not informed").
- **Downloads.** The Excel file is the primary download (it has no text-encoding ambiguity: Google Sheets on a phone read the
  CSV as Windows-1252 and showed `CÃ¢mara`): "Baixar planilha (Excel)" is the whole filtered list, not only the visible page,
  and "Baixar evidências (Excel)" on each row is that row's evidence. The CSV is the secondary option, "Baixar CSV (usuários
  avançados de planilhas)" and "Baixar evidências (CSV)", saved as `text/csv;charset=utf-8`; "Baixar LEIA-ME (.txt)" sits next
  to the CSVs. A note under the buttons says what to do if accents look wrong in a CSV (import it as UTF-8, or use the Excel
  file). They are buttons that fetch the file: "Gerando
  arquivo…" while it is produced (the button is inactive), "Arquivo baixado: N linhas." afterwards, a Portuguese message if
  it fails. Before the click the page states how many rows the list file holds and under which filters, and "Ver o LEIA-ME
  deste arquivo" shows the same text the LEIA-ME file holds. File names: `cotagraph_<indicador>_<filtros>_<aaaa-mm-dd>.csv`
  and `cotagraph_evidencias_<indicador>_<autor>_<beneficiario>_<aaaa-mm-dd>.csv`, with `_LEIA-ME.txt` for the text and `.xlsx`
  in place of `.csv` for the Excel files.
- **Rows** link to the supplier page and to the person or author page of the payer; a quota supplier shared by several
  parliamentarians lists each one. Amendment pages are reached from the person and author pages, not from a row (an
  indicator row sums several amendments).

## Legal-nature groups (`legal_nature_group`)

`supplier.legal_nature` is the CGU "Natureza Jurídica" of amendment beneficiaries (NULL for quota-only
suppliers). The function folds accents and case and matches CONCLA prefixes:

| Group | Natures (prefix) |
| --- | --- |
| `public` | Órgão Público, Autarquia, Fundação Pública, Fundo Público, Consórcio Público, Município, Estado ou Distrito Federal, União (the loader's `public_entity` rule); an absent nature on a `public_entity` supplier |
| `nonprofit` | Associação Privada, Fundação Privada, Organização Religiosa, Serviço Social Autônomo, Entidade Sindical, Partido Político, Fundo Privado, Comunidade Indígena, Fundação ou Associação Domiciliada no Exterior, Estabelecimento no Brasil de Fundação ou Associação Estrangeiras |
| `for_profit` | Sociedade Empresária (all kinds), Sociedade Anônima, Empresário (Individual), Empresa Individual de Responsabilidade Limitada, Sociedade Simples, Consórcio de Sociedades, Grupo de Sociedades, Sociedade em Conta de Participação, Sociedade Unipessoal de Advocacia, Empresa Domiciliada no Exterior, Estabelecimento no Brasil de Sociedade Estrangeira |
| `unknown` | everything else: absent nature, Empresa Pública, Sociedade de Economia Mista, Cooperativa, notaries, condominiums, international bodies, any nature not listed |

`unknown` therefore means "not classified as one of the three groups", not only "not informed". The CGU
publishes the strings verbatim. The prefix list follows the CONCLA legal-nature table and the strings seen
in the exploration; it has **not** been checked against the full distribution of natures in the owner's
data, which the owner should review once the first real ranking exists (open item in `status.md`).

## Wording: never / always

| Never use (accusatory) | Always use (objective, metric-based) |
| --- | --- |
| "Alerta de fraude", "corrupção", "desvio" | "Padrão de concentração orçamentária", "indicador de auditoria cívica" |
| "Empresa de fachada", "empresa recém-criada suspeita" | "Fornecedor com início de atividade recente" |
| "Empresa capturada pelo parlamentar" | "Fornecedor com pagamentos concentrados em único autor (≥ 80 % no período)" |
| "Triangulação", "esquema de emendas" | "Fluxo indireto: autor → ente público convenente → contrato de execução" (planned) |
| "Nepotismo", "sócio laranja", "ex-assessor" | "Vínculo cadastral / homonímia em base pública — confirmar identidade" (the reading of `dirigente_comum`) |
| "Testa de ferro", "rede de laranjas", "entidades de fachada" | "Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar" |

The frontend unit test `frontend/tests/unit/indicators.spec.ts` fails the build when a legal-nature or
author-kind label of the page contains one of the forbidden stems (`fraude`, `corrupç`,
`desvio`, `suspeit`, `esquema`, `laranja`, `nepotismo`, `captur`, `irregular`; accent- and case-insensitive,
`FORBIDDEN_TERMS` in `frontend/src/lib/indicators.ts`) outside the disclaimer's own clause "não constitui acusação,
indício ou prova de irregularidade, ilegalidade ou improbidade"; the gate spec `tests/gates/indicadores.spec.ts`
applies the same finder to the whole rendered page.

## Mandatory disclaimer (verbatim, pt-BR)

Rendered on the page and on every indicator card, written at the top of the LEIA-ME that accompanies every CSV download and on the second sheet of every Excel download, repeated in
`llms.txt`:

> **Aviso legal e metodológico:** os indicadores apresentados pelo Cotagraph são métricas estatísticas
> calculadas automaticamente a partir de bases públicas oficiais (Portal da Transparência/CGU, Câmara dos
> Deputados e Senado Federal). A presença de um parlamentar, órgão público ou empresa nestes indicadores
> reflete apenas padrões matemáticos de concentração, sobreposição ou recorrência de pagamentos públicos e
> **não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade**. Toda hipótese
> investigativa requer verificação documental primária e contraditório.

The list of sources names only what Cotagraph loads (ADR-024 §7); a source is added when its loader ships. The Receita Federal
registry now ships (ADR-028) and feeds `inicio_recente` and `dirigente_comum`: the LEIA-ME of those indicators lists its snapshot with the other sources, but
the verbatim clause above has not been extended and is **pending the maintainer's decision** (it is shown on every surface and compared
verbatim in three places).

## Privacy

Masked individuals are never named, ranked or exported by name (they appear only inside a total). No CPF
is stored or shown by any indicator. `dirigente_comum` matches QSA members by normalised name and the Receita's masked
document inside the view, but no column of the view, the API, the page or a download carries a partner's name, document,
qualification or entry date: a row shows only how many shared partners it has (`partner_count`, ADR-031). Names shown are the public names of parliamentarians, collective
authors and CNPJ-holding suppliers already published by Cotagraph.
