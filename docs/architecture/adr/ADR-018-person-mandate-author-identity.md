---
id: adr-018-person-mandate-author-identity
title: "ADR-018: Person → Mandate → Author Identity Model, Reconciled Across Câmara and Senado (supersedes ADR-010, ADR-011, ADR-012)"
type: adr
status: decided
tags: [identity, data-model, deputies, senators, amendments, siop]
related: [adr-010-deputy-identity-resolution, adr-011-deputy-identity-match-key-errata, adr-012-accent-insensitive-identity, adr-019-faithful-loads-and-data-profiles, spec-data-foundation-v2]
created: 2026-10-07
summary: "Replace the single deputies table keyed by an overloaded camara_id with person (a human), mandate (an office in a house over a period, with its source ids) and author (who authors amendments: a person-mandate, a bancada, a comissão, the relator, or unknown). Câmara↔Senado people are linked by exact normalised civil name + birth date; SIOP author codes map to mandates (they change when a person changes house); ambiguity goes to a review table, never auto-merged."
---

# ADR-018: Person → Mandate → Author Identity Model

## Status

Amended by ADR-021.

Decided — 2026-10-07. Supersedes ADR-010, ADR-011 and ADR-012 (their name-only matching rules).

## Context

ADR-010/011/012 merged SIOP amendment-author ids into Câmara deputy ids by normalised name only.
Research on 2026-10-07 (design spec of 2026-10-07, not in the public copy;
summary in `data/data_freshness_2026-10.md`) showed:

- 117 SIOP-only rows remained; 100 of them are (ex-)senators shown in the UI as "deputados".
- SIOP author codes are per mandate: 51 people carry two codes, switching when they change house.
- Name-only matching across houses is wrong in 12 of 127 cases; exact normalised **civil name +
  birth date** links the 120 known cross-house people with zero collisions (117 exact, 3 by token).
- The CGU file also has collective authors (bancadas, comissões, relator-geral) that are not people.
- The owner decided senators and collective authors are first-class author types (status.md Q5, Q6).

## Decision

1. Tables `person`, `person_identity` (source ids: camara, senado, siop), `mandate` (house,
   house member id, legislature, period, party, UF), `author` (kind ∈ deputy, senator, bancada,
   comissao, relator, unknown; person kinds point to a mandate) and `identity_review`.
2. Match rules, in order: (a) Câmara CPF when two Câmara records exist; (b) exact normalised civil
   name + birth date across houses (`confidence=exact`); (c) token-normalised civil name + birth
   date (`confidence=token`); otherwise a new person. More than one candidate at any step → an
   `identity_review` row; nothing is merged automatically under ambiguity.
3. SIOP author codes map to the mandate whose house and years contain the code's emenda years and
   whose person name matches; collective codes map by documented code ranges to collective authors.
4. Câmara ids remain stable public identifiers (`deputy_{camara_id}` entity ids and
   `/deputies/{camara_id}` routes keep working) through `person_identity`.

## Consequences

- Senators stop being mislabelled; one person's deputy and senator activity is viewable together.
- Identity is auditable (every link has a confidence and method; ambiguous cases are listed).
- Loaders depend on Câmara/Senado identity APIs (detail calls cached on disk).
- `deputies` and the merge/remap code paths become legacy and are removed in the switch-over phase.
