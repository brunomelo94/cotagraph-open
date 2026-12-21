## Summary

<!-- What changed and why. Link the roadmap stage/step and mission (M1–Mn) it serves. -->

## Documentation (required — see docs/process/documentation.md)

- [ ] Every doc that this change made false is updated in this PR (docs map in `docs/process/documentation.md`)
- [ ] `docs/context/status.md` updated if a step/feature finished or a blocker changed
- [ ] New ADR if an architectural decision was made (decided ADRs are never edited)
- [ ] `docs/INDEX.md` updated for any new doc or ADR
- [ ] `frontend/public/llms.txt` updated if the public API changed

## Test plan

- [ ] Backend: `docker compose exec backend python -m pytest tests/`
- [ ] Ingestion (if touched)
- [ ] Frontend: `npx tsc --noEmit`, Playwright missions
