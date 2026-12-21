---
id: adr-029-rfb-multiline-records-and-zip-cache-until-success
title: "ADR-029: RFB Release — Quoted Fields May Span Lines, and the Downloaded ZIPs Are Kept Until the Load Succeeds"
type: adr
status: decided
tags: [data-v2, suppliers, rfb, cnpj, ingestion, reliability]
related: [adr-028-rfb-registry-enrichment-and-qsa-privacy, adr-019-faithful-loads-and-data-profiles, data/etl_pipeline, infrastructure/local_dev]
created: 2026-11-12
summary: "The first real `make rfb` run failed after an 18-minute download because the Receita's CSV members hold quoted fields with line breaks (an address broken over two physical lines), which the line-based reader rejected. The reader now assembles a record from physical lines by quote parity (bounded, still streaming, still a cheap prefix pre-filter, still failing loudly on a real layout change), and the loader keeps the downloaded ZIPs in the cache until the whole load is written (a complete cached ZIP, size equal to the share listing, is reused on retry), so the disk bound becomes the whole release (7.5 GB). Three ADR-028 clauses no longer hold: Decision 2's delete-after-parse (and its \"the disk holds at most the largest ZIP\"), the Consequences' 2.3 GB disk bound, and the per-line framing of the layout check; the rest of ADR-028 stays in force."
---

# ADR-029: RFB Release — Quoted Fields May Span Lines, and the Downloaded ZIPs Are Kept Until the Load Succeeds

## Status

Decided — 2026-11-12. The maintainer approved loading the Receita Federal registry into the live app (PR 47, ADR-028).
The live run `make rfb RFB_SNAPSHOT=2026-10` downloaded Empresas and `Estabelecimentos0.zip` (2.28 GB, about 18 minutes)
and then failed while scanning it; nothing was written. Builds on ADR-028 and replaces three of its clauses (ADR-028
itself stays unedited, as a decided ADR):

- **ADR-028 Decision 2, delete-after-parse** ("download … parse without extracting, delete", "the disk holds at most
  the largest ZIP"): replaced by Decision 2 below, the ZIPs are kept until the whole load succeeds.
- **ADR-028 Consequences, the disk bound** ("never more than the largest ZIP plus the part file (≈ 2.3 GB)"): replaced
  by the whole release, about 7.5 GB (Consequences below).
- **The per-line framing of the layout check** ("one record per line", the check run on each physical line): the check
  now runs on each assembled record (Decision 1 below).

Everything else in ADR-028 stays in force: the privacy gates, data minimisation, the replace-by-partition load and the
supplier pre-filter.

## Context

ADR-028 and the reader documented "one record per line", verified on one partition of the release. The real file has
quoted fields that contain line breaks: line 15,315,205 of `K3241.K03200Y0.D61010.ESTABELE` is the second physical line
of an establishment whose address field was broken, and the reader's per-line layout check (`no quoted cnpj_basico`)
rejected it, as designed for a layout change. A bug found after 18 minutes of download also showed that the loader
threw the ZIP away on failure, so every retry paid the download again.

## Decision

1. **A record is the run of physical lines whose quote characters balance.** `iter_member_lines` joins lines (keeping
   their own terminators) while the number of `"` is odd; a doubled quote inside a field counts twice and leaves the
   parity alone. A line with an even count, when nothing is open, is the record by itself, so the common case costs one
   `str.count` on top of the prefix test. The check "a record starts with a quoted 8-digit root" runs on the assembled
   record: a record that still fails it is a real layout change and raises `RfbFormatError` as before. A record joined
   from more than one physical line is also split and its column count checked even when its root is not wanted, so a
   stray undoubled quote cannot silently swallow the records that follow it (single-line records keep the cheap
   path). A quote that
   stays open for more than 50 physical lines (`MAX_RECORD_LINES`) or to the end of the member raises
   `RfbFormatError`, so a damaged file can neither swallow the rest of the member into memory nor be silently kept.
   Applies to Empresas, Estabelecimentos, Socios and the lookups. The `*_rows` stats now count records.
2. **The loader keeps the ZIPs of the snapshot until the load is written.** `WebDavRelease.open` reuses a cached ZIP whose
   size equals the share listing's `getcontentlength` (no listed size means no trust: it downloads) and downloads
   otherwise (atomic `.part`, three attempts, as before). The ZIPs are deleted by `cleanup()` only after the
   `replace_partition` returned `ok`; a run that raised or logged an `error` partition leaves them for the retry.

## Consequences

- The disk bound changes from "the largest ZIP plus its part file (about 2.3 GB)" to **the whole release, 7.5 GB**
  (`ingestion/.cache/rfb/<YYYY-MM>/`), until the load succeeds. A failed run's ZIPs stay on disk until a later successful run of the same
  snapshot (or `rm -rf ingestion/.cache/rfb/<YYYY-MM>`, root-owned on Linux).
- ADR-028's rejected alternative "keep it cached" stays rejected as a standing cache: the ZIPs are a retry buffer
  that a successful load deletes, never a store.
- The reader still streams (memory is the assembled record, a few hundred bytes, never more than 50 lines).
- Regression tests build fixture members with a field broken over lines (the failing record's `";"` continuation),
  doubled quotes and CRLF, in Empresas, Estabelecimentos, Socios and a lookup, plus the unterminated and runaway quote
  cases; the loader tests cover reuse, the wrong-size re-download and cleanup only after success.
- Not measured: the full-release run on the maintainer's data (see `context/status.md`).
