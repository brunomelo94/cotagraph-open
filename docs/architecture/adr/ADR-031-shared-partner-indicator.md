---
id: adr-031-shared-partner-indicator
title: "ADR-031: Indicator dirigente_comum — a QSA Partner Shared by Entities Paid by the Same Parliamentarian"
type: adr
status: decided
tags: [indicators, read-model, materialized-views, qsa, rfb, privacy, lgpd, journalism, neutral-framing]
related: [adr-024-concentration-indicators, adr-028-rfb-registry-enrichment-and-qsa-privacy, adr-023-amendment-convenios-and-external-links, adr-021-amendment-authors-person-house, data/indicators_methodology, architecture/domain_model]
created: 2026-11-28
summary: "A ninth indicator, dirigente_comum ('Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar'), built from the indicator pilot #1 and approved by the maintainer on 2026-11-28: a natural person of the QSA, keyed by normalised name and the Receita's masked document, in two or more CNPJ roots paid by the same parliamentarian; pairs grouped per parliamentarian and set of entities; same-group (R1) and federated-network (R2) sets excluded; a timeline gate on the QSA entry date; per-entity concentration and payment path (convênio or direct payment). It matches a partner only to the same partner of another company — never to a parliamentarian — and exposes only a count of shared partners."
---

# ADR-031: Indicator `dirigente_comum` — a QSA Partner Shared by Entities Paid by the Same Parliamentarian

## Status

Decided — 2026-11-28. The maintainer approved the indicator after the indicator pilot #1 of 2026-11-20 (query Q9, rules R1 and R2,
the timeline gate, grouping into cases, concentration, convênio vs direct payment). Adds an indicator under ADR-024 (which
foresees "a new indicator is a new migration and a methodology edit") and reads what ADR-028 stores; changes neither.

## Context

The first candidate indicator asked whether one person directs or owns several entities paid by the same
parliamentarian. The pilot ran it read-only on the maintainer's data (Receita snapshot 2026-11): query Q9 gives 938 person–author
pairs (374 people, 257 authors). Most are legitimate at a glance — the same business group (concessionaires of one family,
airport concessions), federated or philanthropic networks (APAE, Pestalozzi, Santa Casa, university support foundations,
cooperative unions) — and half of what remains fails a timeline check (the person entered the QSA after the payments). The
pilot also found that a concentration of a company's receipts in one author says little when the payment is a federal
body's own procurement, and much more when the amendment names the entity in a convênio.

ADR-028 §7 stores the QSA with the Receita's masked CPF and forbids matching partners to parliamentarians before the CC-4
composite rule. The indicator needs a different, narrower match: a partner of one company to the same partner of another.

## Decision

1. **A ninth indicator, `dirigente_comum`.** Public title "Sócio ou dirigente comum a entidades pagas pelo mesmo
   parlamentar"; grain parliamentarian × set of entities over all loaded years; a materialised view
   `indicator_dirigente_comum` (migration 022) refreshed with the other indicator views. Rules, attributes and limits are in
   `data/indicators_methodology.md` (the one home), the pilot's validation numbers with them.
2. **Partner-to-partner matching by the composite key.** Inside the view a QSA natural person is keyed by
   `partner_name_norm` **and** the masked `partner_document` (`***123456**`), the composite rule CC-4 describes; a partner
   without a document is never matched and a name alone never matches. The key links two QSA rows of **companies**, nothing
   else: no partner is joined to a `person`, a mandate, an author, a staffer or a donor, so ADR-028 §7 holds. The reading
   is "vínculo cadastral em base pública — confirmar identidade", never an identity.
3. **Privacy: a count, never the person.** No column of the view, field of the API, cell of a download or label of the page
   carries a partner's name, document, qualification or entry date; a row has `partner_count` (the shared partners who pass the
   timeline gate). Readers who need the people go to the company page's QSA, which shows them under ADR-028 §6.
4. **The pilot's mechanical rules are the method.** Pairs collapse into groups (parliamentarian + exact set of entities).
   R1 (same group: name stem or a common legal-entity partner tying every root) and R2 (a network anchor by legal name)
   exclude a group; the timeline gate (entry on or before the month of the first payment, for every entity) keeps a group
   when at least one shared partner passes. The rules are SQL constants of the migration; changing one is a new migration and
   a methodology edit (ADR-024 §4).
5. **Person grain, not author grain.** As every indicator (ADR-024 §5), the parliamentarian is a person: a deputy author and a
   senator author of one person are one row. At the author grain the view reproduces the pilot exactly (590 groups; 350 left
   by R1 and R2; 261 pairs of 113 authors pass the gate); at the person grain it lists 191 groups of 113 parliamentarians.
6. **Concentration and payment path are attributes, not filters or thresholds.** Each entity carries the parliamentarian's
   share of all the amendment money it received (the common share rule) and its payment path — `convenio` when an amendment of
   the parliamentarian has a convênio whose convenente is the entity (ADR-023 linkage), else `direto` — and the row the
   smallest share and `convenio` / `direto` / `misto`. The list has no money threshold (it is ranked by money; `min_brl`
   narrows it).
7. **Sources.** The catalogue lists `cgu_amendments`, `rfb_cnpj` and `v2_read_model`, so the LEIA-ME names the Receita
   snapshot. The verbatim disclaimer is unchanged (extending its list of sources stays the maintainer's pending decision, as for
   `inicio_recente`).

## Consequences

- The refresh gains one view over `supplier_partner` and the amendment facts (seconds on the maintainer's data).
- A row's `supplier` is the lead entity; the API adds `entities[]`, `entity_count`, `partner_count` and `payment_path` to
  `IndicatorRow` (empty or `null` for the other indicators), and the legal-nature filter matches any entity of the set.
- Name-based R1/R2 miss groups and networks whose names share no stem or anchor word and remove some distinct institutions of
  one city; the QSA has no history, so a partner who left before the snapshot is invisible and a failed gate is not proof of
  absence. Both limits are stated with the indicator.
- Case-level investigation and any CPF handling beyond the Receita's mask stay out of the product.

## Alternatives considered

- **Rank raw pairs (Q9).** Rejected: 938 pairs are 590 groups; the same network appears once per partner and per author.
- **Name-only matching.** Rejected: homonyms are common; the masked digits are the published disambiguator (ADR-028 §6).
- **Show the shared partners on the row.** Rejected: an indicator row would become a list of private people next to a
  parliamentarian's name; the QSA already lives on the company page under its own rules.
- **A concentration or money threshold.** Deferred: the pilot used concentration ≥ 80 % and materiality ≥ R$ 100 mil only to
  choose cases to read; as list rules they would hide convênio cases with several funders. The values are shown instead.
