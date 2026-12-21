---
id: adr-023-amendment-convenios-and-external-links
title: "ADR-023: Amendment Convênios and External Links"
type: adr
status: decided
tags: [data-v2, amendments, convenios, cgu, external-links, privacy]
related: [adr-007-ingestion-separation, adr-019-faithful-loads-and-data-profiles, adr-020-backend-thin-routers-query-modules, adr-021-amendment-authors-person-house, adr-022-v2-switch-over-and-graph-projection]
created: 2026-11-10
summary: "The CGU convênios CSV is persisted as amendment_convenio, a fact whose value_brl is an agreement value and is never summed into amendment money; the file has no convenente CNPJ, so the convenente is linked to a supplier only by name among the same amendment's own beneficiaries (else NULL); the partition is replaced per CGU snapshot; links to the Portal da Transparência / TransfereGov are built in one backend module and allow-listed to official hosts, Portal first (not built yet)."
---

# ADR-023: Amendment Convênios and External Links

## Status

Accepted — 2026-11-10. Records the maintainer's approval of the journalism-exploration calls CC-1
(option A: 2020–2026 history **and** parse `EmendasParlamentares_Convenios.csv`) and CC-3
(option B now, option A later: deep links to the official portals first, TransfereGov
sub-execution data later). Builds on ADR-019 and ADR-021; changes neither. The table and loader
(§1–§4) are built by migration 015; the endpoint (§5) by journalism plan PR A3 and the page and links
UI (§6) by PR A4 (current build state: `context/status.md`).

## Context

`EmendasParlamentares.zip` holds three CSVs. Cotagraph reads two (the per-favorecido payments and
the per-emenda attributes) and downloaded the third, `EmendasParlamentares_Convenios.csv`, only to
throw it away: it measures the **agreement value** of a convênio (a different money concept from a
payment) and the loaders never read it. It is the only open file that names the work object an
emenda paid for ("3ª etapa da pavimentação asfáltica da rodovia PI-391…"), and journalists need
exactly that link between a payment and its object.

Facts verified on the 2026-11-07 snapshot (the numbers are in `data/data_quality.md` A22):

- 12 columns; **no convenente CNPJ**, only a name; no author code (so a row whose emenda code is
  `Sem informação` cannot be attached to any amendment).
- One row is one (emenda, convênio) pair. A convênio can serve several emendas (the same number
  repeats, with the same agreement value, on every row) and an emenda can have many convênios.
- Convênio numbers are 6 characters; some are not purely numeric (`1AAQKR`).
- Only four of the five emenda types occur (no Transferências Especiais: Pix does not use convênios).

## Decision

1. **`amendment_convenio` is a fact table of the Amendments context** (`domain_model.md`): one row
   per source line whose emenda code has an `amendment` row, keyed by `source_row_hash` (ADR-019 §1;
   identical repeated lines stay distinct through the hash ordinal). It stores the convênio number
   exactly as published (`TEXT`, never cast to a number), the row's own `type` slug, the convenente
   name, object, function/subfunction/locality, publication date and `value_brl`.
2. **`value_brl` is the agreement value, never a payment.** It repeats on every row of a shared
   convênio. No view, total, indicator or API field may add it to `amendment_payment` money or sum
   it across rows of the same convênio. It is displayed only as "valor do convênio (valor pactuado,
   não é pagamento)".
3. **One partition per CGU snapshot** (source `cgu_convenios`, key `EmendasParlamentares.zip`),
   replaced in one transaction with the ADR-019 reconciliation (rows and `sum(value_brl)` of the
   kept rows). It runs as the last step of `cgu_amendments_loader`, only when every payment year
   was ok, after orphan amendments were pruned (a pruned amendment loses its convênio rows first).
   Skips are counted, never silent: `skipped_no_code` (the `Sem informação` rows — synthetic codes
   cannot be derived without an author code), `skipped_no_amendment` (the emenda has no `amendment`
   row: pre-2020 emendas, or a type the active profile does not load). Under the `pix` profile the
   partition is empty by construction and is logged `ok`. The convênio step is inside the loader's
   advisory lock and runs before the downloaded ZIP is deleted.
4. **The convenente is linked to a `supplier` only by a conservative name rule.** Because the source
   has no CNPJ, `convenente_supplier_id` is set only when **exactly one** `company` /
   `public_entity` supplier among **the same amendment's payment beneficiaries** has a canonical name
   or alias equal to the convenente name after cleaning (`clean_supplier_name`, accents folded,
   upper case, one space); otherwise it is NULL. There is **never a global name match**: homonym
   public bodies ("FUNDO MUNICIPAL DE SAUDE", "SECRETARIA DE ESTADO DA SEGURANCA PUBLICA") exist in
   every state. `individual_aggregate`, `unidentified` and airline-without-CNPJ suppliers are never
   candidates, so a convênio never names a masked individual. The link is derived and recomputed on
   every load, so the foreign key is `ON DELETE SET NULL`. When the TransfereGov CSVs
   (`siconv_convenio`, journalism plan C1) bring the convenente CNPJ, this rule is replaced by an
   exact CNPJ match in a superseding or amending ADR.
5. **External links are built in one backend module.** Deep links to
   `portaldatransparencia.gov.br` (convênio, emenda and pessoa jurídica pages) and to the
   TransfereGov convênio page are produced by pure functions in a single
   `backend/app/queries/external_links.py`; routers and components never concatenate such URLs. The
   Portal da Transparência page comes first because it carries the object, the situation and the
   convenente and itself links to TransfereGov (CC-3 option B); the TransfereGov link is secondary.
6. **Links go only to an allow-list of official government hosts and are for humans.** Cotagraph never fetches, proxies or scrapes those pages (they answer `405` to non-browser
   clients and sit behind a human check); API tests assert link strings, never hit the URLs. The
   frontend renders them as `target="_blank" rel="noopener noreferrer"` links with an
   "abre em nova aba" hint, and a unit test asserts every external target is on the allow-list.
7. **Privacy.** The table holds institutional names and object texts from a public CGU file; no CPF
   or person name is stored (convenentes are legal entities). Free-text fields go through the same
   whitespace normalisation as other CGU text. The match rule of §4 is why no individual can appear
   as a convenente link. (LGPD framing: `data/data_quality.md` § B1.)

## Consequences

- The amendment page and API can show the work object for a payment (plan A3/A4); until then the
  table is loaded but nothing reads it.
- Money stays unambiguous: payments (`amendment_payment`) are the only amendment money; agreement
  values live in their own column with their own name. Totals, `supplier_totals`, `person_totals`,
  the graph and the future indicators are unchanged by this ADR.
- About 11 % of kept rows have no convenente link (the name is not among that amendment's own
  beneficiaries); they keep `convenente_name` and are still shown and exported. The rate is measured
  in `data/data_quality.md` A22, not assumed.
- Storage grows by about 37 MB (tables and indexes) on the full 2020–2026 load, relevant to the
  Stage 2 database limit (`infrastructure/free_tier_stack.md`).
- A convênio row stores the row's own type, which can differ from `amendment.type` for the 56 CGU
  codes that carry two types; readers must not assume they are equal.
- The CGU may add a convenente CNPJ or rename columns: the reader requires the exact 12-column
  header and fails loudly (`CguFormatError`), and the failure is an `error` partition that keeps the
  previous snapshot's rows.

## Alternatives rejected

- **Global match of the convenente name to any supplier.** Fast to build, wrong for homonyms; a
  false link to another state's health fund is worse than no link.
- **Fuzzy / token matching.** Hides ambiguity inside a threshold; the exact cleaned-name rule is
  explainable to a journalist and measurable.
- **Summing agreement values into amendment totals or showing them as "recebido".** A different
  money concept that repeats per shared convênio; it would double count and mislabel.
- **Storing the convênio number as an integer.** 298 of the 81,700 distinct convênio numbers are not
  purely numeric (e.g. `1AAQKR`), so a numeric column would reject real rows.
- **Fetching the Portal pages server-side to validate links or enrich rows.** The Portal blocks
  non-browser clients, and scraping a government site is outside the project's rules.
