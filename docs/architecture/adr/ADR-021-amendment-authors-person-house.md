---
id: adr-021-amendment-authors-person-house
title: "ADR-021: Amendment Authors Reference a Person and a House (amends ADR-018's author definition); CGU Beneficiary Rules"
type: adr
status: decided
tags: [identity, amendments, siop, authors, suppliers, cgu]
related: [adr-018-person-mandate-author-identity, adr-019-faithful-loads-and-data-profiles, spec-data-foundation-v2]
created: 2026-10-08
summary: "A SIOP author code spans several legislature-mandates, so author rows point to a person and a house (camara | senado) instead of one mandate; an amendment's mandate is derived from person, house and emenda year. Person codes resolve by exact name (civil, display or the mandate's parliamentary name) within a mandate window on the proposal date, then by name tokens; ambiguity goes to identity_review. Collective codes map by range. CGU favorecidos reuse the supplier dimension with the legal nature deciding company vs public entity and masked CPFs aggregated per author."
---

# ADR-021: Amendment Authors Reference a Person and a House

## Status

Decided — 2026-10-08 (controller ruling R2-1 of the Data foundation v2 Phase 2 plan).
Amends ADR-018: its Decision §1 clause "person kinds point to a mandate" and §3 "SIOP author codes
map to the mandate whose house and years contain the code's emenda years" are replaced by
§1–§4 below. The rest of ADR-018 stands. ADR-018 is not edited.

## Context

- Migration 009 gave `author` one `mandate_id`. A Câmara mandate is one row per legislature, and a
  SIOP code covers every year a person sits in one house (e.g. code 2449, Efraim Filho, emenda
  years 2015–2023 = two legislatures; 4270 from 2024 as senator). One mandate per author is wrong
  for most of a code's years (Phase 1 final review, "Phase 2 readiness").
- SIOP names are parliamentary names. A person who sat in both houses has one `person.display_name`
  (from the loader that created the person), so senators known in the Câmara under another name
  (`WEVERTON` vs "Weverton Rocha", `IRAJA`, `DR. HIRAN`) did not match by name.
- Emendas to the budget of year Y are filed in October–November of Y − 1. Testing a mandate on
  1 January of Y rejected members who left office at the end of Y − 1.
- The CGU file (snapshot 2026-10-01, payments 2020–2026): 1,451 author codes — 1,372 person codes,
  49 comissão codes (5001–5049 and 6000–6014, i.e. beyond the research's 5001–5037), 27 bancadas,
  relator 8100 and −99, `S/I`; 583 rows named "X (EX-PARLAMENTAR Y, …)" where a successor X
  indicates the money of ex-member Y's emenda; 159,974 rows to masked-CPF favorecidos; the legal
  nature (`Natureza Jurídica`) of every CNPJ favorecido, which can contradict the CEAP loader's
  name heuristic for public entities (load-order dependency found in the Phase 1 review).

## Decision

1. **Author → person + house.** `author.person_id` (FK `person`) and `author.house`
   (`camara` | `senado`); `author.mandate_id` is dropped. Kinds: `deputy` (house `camara`),
   `senator` (house `senado`), `person_unresolved` (a person code not linked yet; an
   `identity_review` row is open), `bancada` (with UF), `comissao`, `relator`, `unknown` (one row,
   `siop_code 'S/I'`, seeded by migration 011). A check constraint ties kind to person/house.
2. **Mandate of an amendment, derived.** The author person's mandate in the author's house in force
   on the proposal date of the emenda year (1 November of year − 1), else the nearest one
   (`identity_resolution.pick_mandate`). Not stored.
3. **Code ranges.** Bancada 7102–7128 (UF from the name), comissão 5001–5099 and 6000–6099,
   relator-geral 8100 and −99, `S/I` unknown; any other integer code is a person code; a
   non-integer code fails the load. Names that contradict the range are counted on every load.
4. **Person codes → person**, in order: (0) an existing `person_identity(siop, code)` link (manual
   links survive reloads; automatic links are written there too and are sticky — to correct one,
   delete it and reload); (1) exact normalised name against the civil name, the person's display
   name and every mandate's parliamentary name (`mandate.display_name`, filled by the identity
   loaders), keeping only persons with a mandate in force on the proposal date of at least one of
   the code's emenda years; (2) the same with a name-token subset (≥ 2 tokens). One candidate →
   linked (`confidence` exact/token), house = the house whose mandates cover most of the code's
   years. Several candidates, a name match only outside every window, or no match →
   `person_unresolved` + open `identity_review(source='siop')`. Never merged under ambiguity.
   Known limitation: a manual link whose person has no mandate covering any proposal date stays
   `person_unresolved` (`linked_person_outside_window`); the fix is to correct the mandate data.
5. **EX-PARLAMENTAR rows.** The code's holder is named by its plain rows; the successor X is kept
   on each payment (`indicated_by_name`, and `indicated_by_person_id` when exactly one person with
   that name has a mandate in force in the payment month).
6. **Beneficiaries reuse `supplier`** (new columns `legal_nature`, `uf`, `municipality`). For a
   valid CNPJ the CGU legal nature decides the kind — CONCLA "Administração Pública" group
   (órgão público, autarquia, fundação pública, fundo público, consórcio público, município,
   estado/DF, União) → `public_entity`, any other nature → `company` — in either load order (the
   CEAP loader never overrides an existing kind; the CGU loader overrides only when it has a
   nature). Known public CNPJs keep `public_entity` and their note: Banco do Brasil
   `00000000000191` is a payment intermediary, to be excluded from the graph (Phase 3). Masked-CPF
   favorecidos → one `individual_aggregate` per author (`individual:author:<id>`), no name, no code.
   Other codes (generic registrations, management units, `-8`) → `unidentified`; the CGU
   "Tipo Favorecido" stays on the payment row. A CNPJ supplier named by CEAP quota rows keeps the
   CEAP most-money name; otherwise the newest CGU name is canonical.

## Consequences

- One author row per SIOP code, valid for every year of the code; per-year mandates come from the
  rule in §2, so Phase 3 queries need that rule once (ADR-020: shared rules live once).
- Prototype on the 2026-10-01 snapshot: 1,368 of 1,372 person codes linked automatically
  (1,181 Câmara, 187 Senado); 4 go to review (two homonym codes "PEDRO CHAVES", two names with no
  identity match).
- `mandate.display_name` makes the identity loaders slightly richer; re-running them from the HTTP
  cache fills it.
- `author.kind` gains `person_unresolved`; consumers must not show such authors as persons.

## Alternatives considered

- **Author → first mandate** (keep `mandate_id`): wrong for every later legislature of the code.
- **author_mandate join table** (code × mandate): duplicates what person + house + year already
  determine and must be rebuilt whenever mandates change.
- **Electoral-name-only matching** (ADR-010/011/012): rejected by ADR-018's evidence (12 of 127
  wrong); the window plus "one candidate only" replaces the birth date the SIOP file lacks.
