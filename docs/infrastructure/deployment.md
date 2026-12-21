---
id: infra-deployment
title: "Cloud Deployment — Cloud Run + Vercel"
type: infrastructure
status: planned
tags: [deployment, cloud-run, vercel, gcp, github-actions, build-phase-5]
related: [infrastructure/free_tier_stack, process/cicd_pipeline, architecture/adr/ADR-008-free-tier-cloud]
created: 2026-04-07
updated: 2026-11-28
summary: "Planned production deployment (ADR-008): FastAPI on Google Cloud Run, React on Vercel, PostgreSQL on Supabase, Neo4j on AuraDB Free. Triggered by GitHub Actions on merge to master. Target: Build Phase 5 — not started."
---

# Cloud Deployment

> **Note:** Cloud deployment is **Build Phase 5** in `context/status.md` and has
> **not started**. Nothing below exists yet: there is no `.github/workflows/`
> directory, no cloud project, and no production secrets. This document is
> the plan, kept consistent with ADR-008.

## Known gaps to close before deploying (verified against the code 2026-10-05)

- **Default branch is `master`**, not `main` — the triggers below use `master`.
- **CORS:** `backend/app/main.py` allows only `http://localhost:3000`; the
  Vercel origin must be added (ideally from an env var).
- **Backend image runs `uvicorn --reload`** (`backend/Dockerfile` CMD) — fine
  for local dev, wrong for production; Cloud Run needs a non-reload command
  and should honour `$PORT`.
- **Migrations:** nothing runs `alembic upgrade head` (001–022, including the
  v2 read model materialised views, amendment_convenio, the indicator views, person_identity.photo_url and person.cpf_mask_hash; see `architecture/database_schema.md`) against the cloud database; add a
  deploy step or a one-off job. A fresh cloud database has empty legacy tables, so 014 drops them without
  a backup; a database migrated from a pre-P3-7 copy needs the legacy retirement runbook
  (`infrastructure/local_dev.md`).
- **Amendments source downloadable:** Closed — `cgu_amendments_loader.py`
  downloads CGU `EmendasParlamentares.zip` directly, requiring only that
  `make identity` runs first. Scheduled CI runs do not depend on any local file
  (the legacy local-CSV loader was removed in P3-7).
- **Graph budget:** the local graph is at 172,623 of AuraDB Free's 200,000
  nodes + relationships (measured 2026-10-06 after the CEAP refresh; see `free_tier_stack.md`).
- **Cache:** there is no cache in the stack (ADR-017); reintroduce only with a measured need.

## Architecture

```
GitHub (source) → GitHub Actions CI/CD
  ├── Backend: docker build → push GHCR → gcloud run deploy → Cloud Run
  └── Frontend: Vercel auto-deploys from GitHub (no CI step needed)

Databases: managed services, no deployment needed
  ├── PostgreSQL → Supabase (always running)
  └── Neo4j → AuraDB Free (always running)
```

---

## Backend: Google Cloud Run

**Trigger:** GitHub Actions CD workflow on merge to `master`

```yaml
# .github/workflows/deploy.yml (planned)
- name: Deploy to Cloud Run
  run: |
    docker build -t ghcr.io/brunomelo94/cotagraph-backend:$GITHUB_SHA ./backend
    docker push ghcr.io/brunomelo94/cotagraph-backend:$GITHUB_SHA
    gcloud run deploy cotagraph-backend \
      --image ghcr.io/brunomelo94/cotagraph-backend:$GITHUB_SHA \
      --region us-east1 \
      --platform managed \
      --allow-unauthenticated \
      --memory 512Mi \
      --cpu 1 \
      --min-instances 0 \
      --max-instances 3 \
      --set-env-vars NEO4J_URI=${{ secrets.NEO4J_URI }},DATABASE_URL=${{ secrets.DATABASE_URL }}
```

**Cold start time:** ~3–5 seconds (Cloud Run scales to zero). Acceptable for low-traffic MVP.  
**To eliminate cold starts:** Set `--min-instances 1` (~$5/month — conflicts with the $0/month constraint; not planned).

---

## Frontend: Vercel

**Trigger:** Automatic — Vercel GitHub integration watches the `master` branch.

No CI step needed. Push to `master` → Vercel builds and deploys in ~60 seconds.

Note: `npm run build` is `tsc --noEmit && vite build` (no `.js` is emitted into
`src/`).

**Environment variables set in Vercel dashboard:**
- `VITE_API_URL` = Cloud Run service URL (e.g. `https://cotagraph-backend-xxx-ue.a.run.app`); `frontend/src/api/client.ts` prefixes every request with it.

---

## Production Environment Variables (GitHub Secrets)

All secrets stored in GitHub → Settings → Secrets and Variables → Actions:

| Secret | Value |
| --- | --- |
| `NEO4J_URI` | AuraDB connection URI |
| `NEO4J_PASSWORD` | AuraDB password |
| `DATABASE_URL` | Supabase connection string |
| `GCP_SA_KEY` | Google Cloud service account JSON (for `gcloud` CLI) |
| `GCP_PROJECT_ID` | Google Cloud project ID |

---

## ETL in Production

Planned as a GitHub Actions scheduled workflow. The real pipelines and
their required order are in `data/etl_pipeline.md`: identity first, then the
quota and amendment loaders (each ends with the read-model refresh), then the
graph rebuild (`v2_graph_loader` with the deployed `DATA_PROFILE=free_tier`).
Loaders must be invoked in module mode (`python -m pipelines.<module>`)
from the `ingestion/` directory, because they import `pipelines.*`. A
sketch for the workflow:

```yaml
# .github/workflows/etl.yml (planned)
on:
  schedule:
    - cron: '0 3 * * 1'   # Monday 03:00 UTC
  workflow_dispatch:        # Allow manual trigger

jobs:
  ingest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.12' }
      - run: pip install -e ingestion/
      - working-directory: ingestion
        run: |
          python -m pipelines.ceap_v2_loader --years "$(date +%Y)"
          python -m pipelines.ceaps_loader --years "$(date +%Y)"
          python -m pipelines.cgu_amendments_loader --years "$(date +%Y)" --profile free_tier
          python -m pipelines.v2_graph_loader --profile free_tier
        env:
          DATABASE_URL: ${{ secrets.DATABASE_URL }}
          NEO4J_URI: ${{ secrets.NEO4J_URI }}
          NEO4J_PASSWORD: ${{ secrets.NEO4J_PASSWORD }}
```

---

## Environments

| Environment | Branch | Backend | Frontend | Database |
| --- | --- | --- | --- | --- |
| Local dev | any | localhost:8000 | localhost:3000 | Docker Compose |
| Production | master | Cloud Run | Vercel | Supabase + AuraDB Free |

No staging environment is planned. The Playwright acceptance tests (`frontend/tests/missions.spec.ts`) run against the local dev server.
