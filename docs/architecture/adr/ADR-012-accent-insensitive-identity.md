---
id: adr-012-accent-insensitive-identity
title: "ADR-012: Accent-Insensitive Deputy Identity Match Key (Partially Supersedes ADR-010, ADR-011)"
type: adr
status: superseded
tags: [data-quality, identity-resolution, migration, ingestion, phase0, unaccent]
related: [adr-010-deputy-identity-resolution, adr-011-deputy-identity-match-key-errata]
created: 2026-08-09
updated: 2026-10-27
summary: "ADR-010/ADR-011's strict upper(name) match key leaves pairs unmerged when the two sources disagree on diacritics — the amendments (SIOP) source writes names unaccented in caps while the Câmara source writes them properly accented. The match key becomes upper(unaccent(name)) / normalize_name(), recovering 155 additional strict 1:1 pairs. The uniqueness-on-both-sides rule and the manual-review bucket are otherwise unchanged."
---

# ADR-012: Accent-Insensitive Deputy Identity Match Key (Partially Supersedes ADR-010, ADR-011)

## Status

Superseded by ADR-018 (2026-10-07).

Decided — 2026-08-09

Partially supersedes ADR-010 (Decision clause 2's match-key text only) and
ADR-011 (its Decision's match-key text only). Both said `upper(name)`; the key
becomes `upper(unaccent(name))` (SQL) / `normalize_name()` (Python). All other
content of ADR-010 and ADR-011 — the canonical-ID choice, the strict
uniqueness-on-both-sides rule, the manual-review bucket, the migration steps,
and their Consequences — remain in force, unchanged.

## Context

ADR-010 (as corrected by ADR-011) adopted a strict 1:1 match on `upper(name)`
between SIOP-side (amendments-only) and Câmara-side (CEAP-backed) deputy rows.
That rule assumed the only variance between the two sources was letter case.
It is not: the two sources also disagree on diacritics.

- The **amendments (SIOP)** source writes names unaccented, in caps, e.g.
  `ABILIO SANTANA`.
- The **Câmara (CEAP)** source writes names properly accented, in natural
  case, e.g. `Abílio Santana`.

`upper(name)` alone treats `ABILIO SANTANA` and `ABÍLIO SANTANA` as different
strings (`Í` vs `I` do not collate under `upper()`), so every such pair was
left in the "no match" set and never migrated by `merge_deputy_identities.py`,
even though the strict-uniqueness rule would otherwise have paired them
cleanly.

Running `find_merge_pairs()` with an accent-insensitive key against the real
database recovers **155 additional strict 1:1 pairs** beyond what
`upper(name)` alone found — these are names that are unique on both sides once
diacritics are ignored, exactly the same fail-safe criterion ADR-010 Decision
clause 2 already requires. No new ambiguity is introduced: normalising
diacritics before bucketing does not merge any name that was unique under
`upper(name)` with a name that wasn't — it only widens which byte-identical
strings are treated as the same key.

`ALAN RICK` is the shape of what stays in the manual-review bucket: there are
two SIOP-side rows for this name, so even after accent normalisation the SIOP
side is ambiguous (2 candidates) and the pair is correctly excluded — the
same fail-safe behaviour ADR-010/ADR-011 already specify for homonyms, now
also applied post-normalisation.

## Decision

The match key for deputy identity resolution, wherever ADR-010/ADR-011 said
`upper(name)`, is corrected to:

**Strict 1:1 match on `upper(unaccent(name))`** (SQL, via the PostgreSQL
`unaccent` extension) / **`normalize_name(name)`** (Python, via NFD
decomposition with combining marks stripped) — over the same two candidate
sets defined in ADR-010/ADR-011:

- **SIOP candidate**: a `deputies` row with at least one row in `amendments`
  AND zero rows in `ceap_expenses`.
- **Câmara candidate**: a `deputies` row with at least one row in
  `ceap_expenses`.

A SIOP candidate is paired with a Câmara candidate only when the normalised
name is identical **and** that normalised name is unique among SIOP
candidates **and** unique among Câmara candidates. This is the same
strict-uniqueness-on-both-sides rule as ADR-010 Decision clause 2 and
ADR-011 — **unchanged** — applied to a wider (accent-insensitive) notion of
"identical name."

Implementation:

- `ingestion/pipelines/common.py::normalize_name(name)` — new function.
  Uppercases and strips diacritics via `unicodedata` NFD decomposition,
  discarding combining marks (`unicodedata.category(ch) == "Mn"`), then
  renormalises to NFC. Used by `find_merge_pairs()` to bucket candidates in
  Python, by Task 3 for supplier name handling, and by Phase 1 search.
- `ingestion/pipelines/common.py::resolve_canonical_id(conn, name)` —
  unchanged signature; its SQL now matches on
  `upper(unaccent(name)) = upper(unaccent(:name))` instead of
  `upper(name) = upper(:name)`.
- `ingestion/pipelines/merge_deputy_identities.py::find_merge_pairs()` — the
  SQL no longer computes `upper(name)` in-database; it selects the raw `name`
  and buckets candidates by `normalize_name(row["name"])` in Python, so both
  the one-time migration and `resolve_canonical_id()` (used by the
  amendments loader per ADR-011 Decision clause 5) apply identical
  normalisation logic.
- `backend/alembic/versions/003_text_search_extensions.py` — new migration,
  `CREATE EXTENSION IF NOT EXISTS unaccent` and `pg_trgm`. `pg_trgm` is not
  used by this ADR's match key but is provisioned now for Phase 1 fuzzy
  search, to avoid a second migration for the same "text search extensions"
  concern.

The strict-uniqueness rule, the manual-review bucket for ambiguous names, and
every other decision in ADR-010/ADR-011 (canonical ID = Câmara ID, migration
steps for PostgreSQL and Neo4j, unmatched rows left untouched) are **not
altered** and remain in force as written.

## Rationale

- **The two sources disagree on diacritics, not just case.** This is a
  distinct, additional source of false negatives beyond the case-sensitivity
  problem ADR-010 already solved with `upper()`. Fixing it requires
  normalising diacritics, not just case.
- **155 additional pairs is a meaningful, previously-invisible chunk of the
  duplicate-identity problem.** These are real parliamentarians who were
  incorrectly split into two rows (one with amendments, one with CEAP data)
  purely because of an accent mismatch between two data sources describing
  the same name.
- **The fail-safe property is preserved.** Accent normalisation only widens
  which strings compare equal; it never narrows the uniqueness check. A name
  that was ambiguous under `upper(name)` (e.g. `ALAN RICK`, two SIOP rows)
  is still ambiguous under `upper(unaccent(name))` and remains correctly
  unmerged in the manual-review bucket.
- **One shared normalisation function, not two SQL dialects of the same
  rule.** `find_merge_pairs()` previously computed `upper(d.name)` inside
  the SQL `SELECT`; moving the normalisation into Python
  (`normalize_name()`) means the migration script and `resolve_canonical_id()`
  (SQL-side `unaccent()`) are visibly the same rule, expressed once in
  Python for the batch case and once in SQL for the single-lookup case, both
  documented here rather than drifting independently.
- **`unaccent` is a stable, first-party PostgreSQL extension** (part of
  `contrib`), not a new dependency — the only new requirement is enabling it
  in the target database, which migration 003 does idempotently
  (`CREATE EXTENSION IF NOT EXISTS`).

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Leave `upper(name)` as the match key, treat accent mismatches as part of the existing manual-review bucket | Silently discards 155 confident, unambiguous merges that the existing strict-uniqueness rule would resolve automatically if diacritics were normalised first — no ambiguity is introduced by fixing this |
| Normalise accents only in `resolve_canonical_id()` (the loader-side fix), leave `find_merge_pairs()` on `upper(name)` | Would leave the one-time migration and the ongoing loader using two different match keys, silently reproducing the exact kind of drift ADR-011 exists to correct — the migration must recover the same 155 pairs the loader would then avoid re-splitting |
| Implement accent-folding as a Python regex/translation table instead of `unicodedata` NFD + PostgreSQL `unaccent` | Reinvents a well-tested Unicode normalisation and a first-party PostgreSQL extension; more surface area for subtle bugs (incomplete accent tables) for no benefit |

## Consequences

- ADR-010 and ADR-011 each gain an entry for
  `adr-012-accent-insensitive-identity` in their `related:` frontmatter list
  and a one-line "Partially superseded by ADR-012 (match key only)" note
  under their Status heading; no other line in either file is edited, per
  project policy (a decided ADR is never modified in place).
- `merge_deputy_identities.py` run against the real database migrates 155
  more pairs than a same-day run using `upper(name)` alone would have; the
  `deputies` table count drops accordingly.
- `backend/alembic/versions/003_text_search_extensions.py` must be applied
  (`alembic upgrade head`) before `resolve_canonical_id()`'s SQL (which calls
  `unaccent()`) or the new `test_text_search_extensions.py` tests will fail
  with `function unaccent(unknown) does not exist`.
- The manual-review bucket (homonyms ambiguous even after accent
  normalisation, e.g. `ALAN RICK`) remains a visible, accepted residual,
  unchanged from ADR-010/ADR-011 — revisit only with a safe disambiguation
  signal (e.g. birthdate), as already noted in ADR-010's Consequences.
- `normalize_name()` is now a shared, reusable primitive (`pipelines.common`)
  available to Task 3 (supplier name handling) and Phase 1 (search), beyond
  its use here.
