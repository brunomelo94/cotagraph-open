---
id: adr-025-official-parliamentarian-photos
title: "ADR-025: Official Parliamentarian Photos"
type: adr
status: decided
tags: [data-v2, identity, photos, frontend, privacy]
related: [adr-016-design-system-and-visual-identity, adr-018-person-mandate-author-identity, adr-019-faithful-loads-and-data-profiles, adr-020-backend-thin-routers-query-modules]
created: 2026-11-10
summary: "The official photo of a deputy or senator is stored as a URL on person_identity.photo_url (one per house identity, refreshed by each identity loader, https and .leg.br only), never as an image file; the API picks the photo of the house of the person's current mandate; the frontend hotlinks it through one Avatar component with an initials fallback, placed only beside a person's name."
---

# ADR-025: Official Parliamentarian Photos

## Status

Accepted — 2026-11-10. Maintainer request: show the official photos of deputies and senators where
they help a reader recognise who is who, designed on purpose.

## Context

Both houses publish an official portrait per parliamentarian on their own open-data APIs, verified
on 2026-11-10 against the live services:

- **Câmara:** `/api/v2/deputados` (list rows) and `/deputados/{id}` (`ultimoStatus.urlFoto`) return
  `https://www.camara.leg.br/internet/deputado/bandep/{id}.jpg`. The pattern is stable but is
  published, so it is read rather than derived; a former deputy's file can be missing (404).
- **Senado:** `/dadosabertos/senador/{code}` returns `IdentificacaoParlamentar.UrlFotoParlamentar`
  as `http://www.senado.leg.br/senadores/img/fotos-oficiais/senador{code}.jpg`, which redirects to
  `https://legis.senado.leg.br/senadores/fotos-oficiais/{code}`. The `http://` scheme would be blocked
  as mixed content on an https page; the https form of the same URL works.

The project must stay at $0/month and must not republish third-party media it does not need to.

## Decision

1. **Store the URL, never the image.** Migration 017 adds the nullable `person_identity.photo_url`.
   It lives on the source identity, not on `person`: a person with a Câmara and a Senado identity has
   one official photo per house, and each identity loader owns its own house's value.
2. **The source value is read, not derived.** `camara_identity_loader` takes the detail's
   `ultimoStatus.urlFoto` (the list row of the latest legislature is the fallback);
   `senado_identity_loader` takes `UrlFotoParlamentar`. If a house moves its files, the next
   identity load follows with no code change. Every load rewrites the value on existing identities
   too (the link to the person never moves) and clears it when the source drops it.
3. **Only https URLs on `.leg.br` are kept** (`normalize.normalize_photo_url`: `http` is upgraded,
   any other scheme, host, userinfo or length > 500 → NULL). The URL ends up in `<img src>`, so the
   allow-list is enforced when it is written and again by the frontend before it is rendered.
4. **One read rule for every reader** (`queries/people.photo_url_sql`, `photo_urls`): the photo of
   the identity in the house of the person's current mandate, else any house's photo, latest
   identity first. The Parlamentares list, person detail (and the `/deputies` compatibility shapes),
   search, supplier payers, graph expansion node data and the top-spenders ranking all return
   `photo_url`; the graph projection holds no photo, so a changed URL never needs a graph rebuild.
5. **The frontend hotlinks through one component** (`components/ds/Avatar.tsx`): lazy, async-decoded,
   `referrerpolicy="no-referrer"`, fixed box so nothing shifts, initials underneath as the fallback
   for no URL, a failed load or a non-official host. Placements and sizes are in
   `architecture/frontend_components.md` § "Official photos".

## Consequences

- No image binary is stored, proxied or cached by Cotagraph; availability depends on the houses'
  servers, and the fallback makes an unavailable photo a cosmetic loss only.
- The browser sends no `Referer` to the houses' servers, so reading a page does not tell them which
  Cotagraph page the reader is on.
- Authors that are not people (bancada, comissão, relator, unresolved) and suppliers have no photo
  by construction; no placeholder portrait is drawn for them.
- Photos are not part of the graph canvas: hundreds of third-party image requests per graph and
  photos competing with the labels would cost more than they help. The node card shows the photo of
  the one person the reader selected.
