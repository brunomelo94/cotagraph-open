---
id: adr-017-remove-redis-until-needed
title: "ADR-017: Remove Redis Until a Measured Need Exists"
type: adr
status: decided
tags: [redis, infrastructure, stack, health, stage-1a]
related: [adr-008-free-tier-cloud, adr-014-postgres-trigram-search]
created: 2026-10-06
summary: "Redis was connected at startup and pinged by /health but nothing read or wrote it, yet the app could not start without it. The service, client, config and dependency are removed; it may return only through a new ADR backed by a measured caching or queue need. Supersedes ADR-008's Upstash line."
---

# ADR-017: Remove Redis Until a Measured Need Exists

## Status

Decided — 2026-10-06

## Context

Redis was connected at startup and pinged by `/health`, but nothing read or wrote to it,
and the app could not start without it. Components enter this stack only for a real,
measured need, so an idle Redis contradicts the project's principles.

## Decision

Remove the Redis service, client, config and dependency. Reintroduce it only with a
measured caching or queue need, through a new ADR.

## Consequences

- One less container to run locally and in production.
- `/health` reports PostgreSQL and Neo4j only.
- ADR-008's Upstash line is superseded.

## Evidence

At the time of the removal commit (`c58eee3`) the code and the docs touched by task D
were purged of Redis (`grep -rni redis` over code, compose and the main docs). A final
review on 2026-10-06 found follow-ups that the original sweep missed (the `stack-up`
skill's Redis waits, `/health` described as checking three services in
`backend_guide.md`, a leftover Upstash mention in `deployment.md`); they were fixed in the
"final-review fixes (1a)" commits. Remaining mentions of Redis/Upstash in ADR-008 and
ADR-014 are historical and intentionally unchanged.
