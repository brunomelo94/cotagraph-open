---
id: adr-011-deputy-identity-match-key-errata
title: "ADR-011: Errata — Deputy Identity Match Key Is Name-Only, Not Name+UF (Partially Supersedes ADR-010)"
type: adr
status: superseded
tags: [data-quality, identity-resolution, migration, ingestion, phase4, errata]
related: [adr-010-deputy-identity-resolution, adr-012-accent-insensitive-identity]
created: 2026-08-09
updated: 2026-10-27
summary: "ADR-010's own analysis proves amendment-side deputies.state is a beneficiary UF, not the deputy's, and its Decision correctly adopts a strict upper(name)-only match — but three other passages of the same ADR (a Rationale bullet, Decision clause 5, and its frontmatter summary) still describe a name+UF rule, contradicting the Decision. This errata corrects those three passages only; the implemented code already follows the name-only rule and needs no change."
---

# ADR-011: Errata — Deputy Identity Match Key Is Name-Only, Not Name+UF (Partially Supersedes ADR-010)

## Status

Superseded by ADR-018 (2026-10-07).

Decided — 2026-08-09

Partially supersedes ADR-010 (the "Rationale" bullet on `name + UF`, the
match-key text in Decision clause 5, and the "unique name+UF match" phrase in
its frontmatter `summary:` field only). All other parts of ADR-010 —
Decision clauses 1–4, Alternatives Considered, and Consequences — remain in
force, unchanged.

Partially superseded by ADR-012 (match key only).

## Context

ADR-010's own match-quality analysis table shows `name + UF` matched 530
amendment rows and explicitly **rejects** it as a match key, because the
amendment-side `deputies.state` column is populated from the CSV's
beneficiary UF, not the deputy's own UF (`amendments_loader.py`,
`load_postgres`: `"state": r["uf"]`). The analysis gives a concrete
counter-example: `BIA KICIS` is `PL`/`DF`, but her amendment row carries UF
`SP` (a beneficiary's state) — so a `name + UF` rule would fail to match her,
and could in principle pair two different people who happen to share a name
and a beneficiary-derived UF. Decision clause 2 correctly encodes the
conclusion of that analysis: **strict 1:1 match on `upper(name)` only**,
with party and UF both explicitly excluded as match keys.

However, three other passages in the same document were not updated to match
that conclusion and still describe a `name + UF` rule:

1. The **Rationale** section: "`name + UF` is provably safe here — 0
   ambiguity on real data; party is demonstrably unstable and would wrongly
   split ~150 real matches." — this is the same claim the Context/analysis
   section itself disproves (UF is beneficiary-derived, not deputy-derived;
   `name + UF` was rejected, not adopted).
2. **Decision clause 5**: "...(same `name + UF` rule against the `deputies`
   table, falling back to the SIOP ID only when no Câmara match exists)." —
   this instructs the amendments-loader fix to use a match key that clause 2,
   three lines above it, explicitly rejects.
3. The **frontmatter `summary:` field**: "via a unique name+UF match" — the
   same rejected key, restated in the document's own one-line abstract.

Per project policy ("Do not modify a decided ADR — write a new one that
supersedes it"), ADR-010 is not edited beyond a pointer to this document.

**Verification against the implemented code** (both written under ADR-010,
before this errata): `ingestion/pipelines/common.py::resolve_canonical_id()`
and `ingestion/pipelines/merge_deputy_identities.py::find_merge_pairs()` both
match on `upper(name)` alone — neither queries nor filters on `state`/UF or
`party` in any form. The implementation already follows the name-only rule
correctly; the drift was confined to these three passages of ADR-010's prose,
and no code change results from this errata.

## Decision

The operative match rule for deputy identity resolution, wherever ADR-010
said `name + UF`, is corrected to:

**Strict 1:1 match on `upper(name)` only**, over these two candidate sets:

- **SIOP candidate**: a `deputies` row with at least one row in `amendments`
  AND zero rows in `ceap_expenses`.
- **Câmara candidate**: a `deputies` row with at least one row in
  `ceap_expenses`.

A SIOP candidate is paired with a Câmara candidate only when `upper(name)` is
identical **and** that name is unique among SIOP candidates **and** unique
among Câmara candidates. Names that are ambiguous on either side are left
unpaired (manual-review bucket), per ADR-010 Decision clause 2 and clause 4 —
unchanged by this errata.

This corrects, specifically:

- The **Rationale** bullet, which is struck and replaced by: "Name-only
  matching is provably safe here — 0 ambiguity on real data when restricted
  to names unique on both sides; party is demonstrably unstable (label
  variants, mid-term switching) and amendment-side UF is a beneficiary UF,
  not the deputy's, so neither is usable as a match key."
- **Decision clause 5**, whose *intent* — fix `amendments_loader.py` to
  resolve author → Câmara ID at load time, falling back to the SIOP ID only
  when no match exists, so future loads don't recreate the duplicates the
  ADR-010 migration removes — **stands unchanged**. Only its match key
  changes, from "same `name + UF` rule" to "same strict `upper(name)`-only
  rule (see `resolve_canonical_id()` in `ingestion/pipelines/common.py`),
  shared with the one-time migration (`merge_deputy_identities.py`) so both
  apply identical matching logic."
- The **frontmatter `summary:` field**, which says the migration proceeds
  "via a unique name+UF match" — this phrase is corrected to read "via a
  strict 1:1 `upper(name)` match," consistent with Decision clause 2.

ADR-010's Decision clauses 1–4 (canonical ID = Câmara ID; strict 1:1
name-only match; migration steps for PostgreSQL and Neo4j; unmatched rows
left untouched) and its full Consequences section are **not altered** and
remain in force as written.

## Rationale

- **The ADR's own evidence contradicts the two corrected passages.** The
  Context section's match-quality table and the `BIA KICIS` counter-example
  were already in ADR-010 and already prove `name + UF` is unsafe — the
  Rationale bullet and clause 5 simply hadn't been brought into line with
  that finding before the ADR was marked Decided.
- **Beneficiary-UF corruption is structural, not incidental.** The amendment
  CSV has no deputy-UF column; `load_postgres` has no other UF source to draw
  from. Any future edit that re-introduces `name + UF` matching (e.g. someone
  implementing clause 5 literally as written) would reproduce the exact
  false-negative ADR-010 already documented (`BIA KICIS`) and risk false
  positives for other homonym/beneficiary-UF collisions.
- **No code changes follow from this errata.** `resolve_canonical_id()` and
  `find_merge_pairs()` were implemented against Decision clause 2 (name-only),
  not against the contradictory prose — this errata brings the document in
  line with the code and with the ADR's own analysis, rather than the other
  way around.
- **A new ADR, not an edit, per project policy.** ADR-010 is Decided; its
  text is corrected here rather than in place, preserving its history while
  removing the internal contradiction going forward.

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Edit ADR-010's Rationale and clause 5 text directly | Violates the project rule that a decided ADR is never modified in place; would erase the historical record of the drift |
| Leave the contradiction as-is, since the code already implements the correct rule | An ADR whose Decision and Rationale disagree is a live hazard — anyone implementing clause 5 from the text alone (rather than reading the code) would reintroduce the beneficiary-UF bug ADR-010 exists to fix |
| Re-litigate the match key from scratch (new analysis) | Unnecessary — ADR-010's own analysis already proves the point; this is a documentation errata, not a new design decision |

## Consequences

- ADR-010 gains a one-line pointer under its Status heading to this document
  and an entry for `adr-011-deputy-identity-match-key-errata` in its `related`
  frontmatter list; no other part of ADR-010 is edited.
- Future readers of ADR-010 must also read this errata for the Rationale
  bullet on `name + UF` and for Decision clause 5's match key; the rest of
  ADR-010 can be read standalone as before.
- No migration, loader, or test changes are required — `common.py`,
  `merge_deputy_identities.py`, and their tests already implement the
  name-only rule this errata documents.
