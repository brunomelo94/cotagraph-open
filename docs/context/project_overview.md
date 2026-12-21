---
id: ctx-project-overview
title: "Project Overview — Cotagraph"
type: context
status: current
tags: [overview, vision, mission, principles, audiences]
created: 2026-04-07
updated: 2026-10-05
summary: "Mission, vision, audiences and guiding principles of Cotagraph. Read before deciding what to build next."
---

# Project Overview — Cotagraph

## Mission

Make the public money that Brazilian federal legislators direct — budget amendments
(Emendas Parlamentares) and the parliamentary allowance (CEAP) — **traceable from both
sides**: from who sent it to who received it, and back. Any person or AI agent should be
able to answer a concrete question about it in a few clicks or one API call.

## Vision

The fastest free way to answer *"who paid whom, how much, and is that normal?"* about
federal parliamentary spending in Brazil.

## Why

- **Emendas Parlamentares:** legislators earmark federal budget to municipalities and
  entities. Since Constitutional Amendment 105/2019, *Transferências Especiais* ("Emendas
  PIX") reach city governments without the usual procurement trail. The dataset loaded
  today covers 2020–2024 and totals ~R$ 20.7B (R$ 7.68B paid in 2024 alone).
- **CEAP:** each deputy has a monthly allowance (value varies by state) for office, travel,
  fuel, food and communication expenses, paid to private suppliers.

Both datasets are public but dispersed, keyed differently (SIOP ids vs. Câmara ids,
accented vs. unaccented names) and never shown as the network they are. The same company
can receive amendment money and CEAP money from many legislators — that interlock is
invisible in the official portals.

## Who it serves

One backbone serves three audiences. Every capability ships as an **API endpoint**, a
**screen**, and an **agent-readable surface** (`llms.txt` today, MCP tools later), so no
audience costs a separate product.

| Audience | What they need | Representative question |
| --- | --- | --- |
| Journalist / researcher | Depth: rankings, comparisons, outliers, exportable evidence | "Which deputies paid this company, and since when?" |
| Citizen | A simple entry point and plain-language summaries | "What did my deputy do with public money?" |
| AI agent | Stable, documented, typed endpoints | Any of the above, answered programmatically |

Focus is protected by **missions**: every feature must make a concrete user question
answerable end to end (M1–M5 from the exploration overhaul, more added in the roadmap).
A feature that answers no mission waits.

## Guiding principles

1. **Useful, stable, beautiful — then public.** Product quality comes before deployment;
   observability comes after deployment.
2. **Need-driven stack.** A component (cache, queue, search engine, …) enters the running
   stack only when it solves a real, observed problem. Unused components are removed.
3. **$0/month, permanently.** Any provider is acceptable as long as it stays free
   (`infrastructure/free_tier_stack.md`).
4. **Only verifiable public data.** Official open-data sources only; no scraping of
   private data; no CPF is ever exposed (legislators' CPFs are kept only as internal hashes,
   ADR-018 and ADR-032; partners only with the Receita's own mask).
5. **Never claim more than the data supports.** Anomaly signals are statistical facts
   ("3× the peer median"), not accusations. AI summaries cite the numbers they use.
6. **Learning is a goal too.** This is a personal civic-tech and learning project; trying
   a technology is a valid reason to build something, but not to keep it in the stack
   without a need (principle 2).

## Data lineage

Since P3-7 every loader downloads its data from the official sources itself (CGU, Câmara,
Senado, Receita Federal); nothing depends on files outside this repository.

## Owner

Bruno Melo — GitHub: `brunomelo94`. Personal project, no deadline.
