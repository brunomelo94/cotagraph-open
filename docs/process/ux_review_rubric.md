---
id: process-ux-review-rubric
title: "UX Review Rubric"
type: process
status: current
tags: [ux, review, process, heuristics, baseline]
created: 2026-10-06
updated: 2026-10-06
summary: "Rubric for Agent UX Reviews over the Cotagraph UI."
---

# UX Review Rubric

## Inputs
- Visual-baseline PNGs at 1280px light/dark.
- Fresh 360px screenshots of the same routes.
- `axe` and `layoutIssues` JSON from the test gates.
- The mission texts M1–M7 from [roadmap](../context/roadmap.md).

## Procedure
Evaluate one heuristic at a time over every screen:
- **Nielsen 1–10 by name:**
  1. Visibility of system status
  2. Match between system and the real world
  3. User control and freedom
  4. Consistency and standards
  5. Error prevention
  6. Recognition rather than recall
  7. Flexibility and efficiency of use
  8. Aesthetic and minimalist design
  9. Help users recognize, diagnose, and recover from errors
  10. Help and documentation
- **Project rules:**
  - Portuguese copy only.
  - Tokens only for colors.
  - Amendment / CEAP colors never swapped.
  - Highlighter token used only in indicators and neutral wording.
  - Money / CNPJ formatting correctly applied.
  - Loading / empty / not-found / failure states present.
  - Chart and graph labels are legible.

## Output
Produce JSON lines with the following format:
`{"id": "...", "heuristic": "...", "screen": "...", "viewport": "...", "evidence": "...", "severity0to4": 0, "confidence": "...", "fix": "..."}`

## Reliability rules
- Run the review twice, keep findings present in both. (Rationale: LLM vision is noisy; self-consistency filters false positives.)
- Never block CI. (Rationale: UX findings are subjective and should not break the build.)
- A confirmed recurring finding becomes a deterministic test. (Rationale: Automated tests prevent regressions cheaper than LLMs.)

## Humans
- 3–5 users.
- Think-aloud on the missions.
- SUS > 68.
- One keyboard-only session (to be completed before Stage 2).
