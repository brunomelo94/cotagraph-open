"""Tests for the docs map parser and the commit-msg doc-drift gate."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from check_doc_drift import evaluate  # noqa: E402
from docs_map import docs_for, load_map  # noqa: E402

SAMPLE = """
intro
<!-- docs-map:start -->
| Source glob | Docs to check |
| --- | --- |
| `backend/app/routers/*` | `architecture/api_contracts.md`, `frontend/public/llms.txt` |
| `frontend/src/pages/*` | `architecture/frontend_components.md` |
<!-- docs-map:end -->
"""


def test_load_map_parses_rows_and_resolves_doc_roots():
    rows = load_map(SAMPLE)
    assert rows == [
        ("backend/app/routers/*", ["docs/architecture/api_contracts.md", "frontend/public/llms.txt"]),
        ("frontend/src/pages/*", ["docs/architecture/frontend_components.md"]),
    ]


def test_real_map_is_parseable_and_nonempty():
    rows = load_map()
    assert len(rows) >= 10
    assert all(docs for _, docs in rows)


def test_every_mapped_doc_exists():
    from docs_map import REPO_ROOT
    missing = {d for _, docs in load_map() for d in docs if not (REPO_ROOT / d).exists()}
    assert not missing, f"docs map points at missing files: {sorted(missing)}"


def test_docs_for_ignores_tests_and_unmapped():
    rows = load_map(SAMPLE)
    assert docs_for("backend/app/routers/graph.py", rows) == [
        "docs/architecture/api_contracts.md", "frontend/public/llms.txt"]
    assert docs_for("backend/tests/test_graph.py", rows) == []
    assert docs_for("frontend/tests/missions.spec.ts", rows) == []
    assert docs_for("README.md", rows) == []


def test_gate_rejects_code_without_docs():
    ok, expected = evaluate(["frontend/src/pages/Dashboard.tsx"], "feat: x", load_map(SAMPLE))
    assert not ok
    assert expected == {"frontend/src/pages/Dashboard.tsx": ["docs/architecture/frontend_components.md"]}


def test_gate_accepts_code_with_a_mapped_doc():
    staged = ["frontend/src/pages/Dashboard.tsx", "docs/architecture/frontend_components.md"]
    assert evaluate(staged, "feat: x", load_map(SAMPLE))[0]


def test_gate_unrelated_doc_does_not_count():
    staged = ["frontend/src/pages/Dashboard.tsx", "docs/context/status.md"]
    assert not evaluate(staged, "feat: x", load_map(SAMPLE))[0]


def test_gate_accepts_explicit_trailer_with_reason_only():
    staged = ["backend/app/routers/graph.py"]
    rows = load_map(SAMPLE)
    assert evaluate(staged, "refactor: rename\n\nDocs-Impact: none — pure rename", rows)[0]
    assert not evaluate(staged, "refactor\n\nDocs-Impact: none", rows)[0]


def test_gate_ignores_commits_without_mapped_source():
    assert evaluate(["README.md", "backend/tests/test_x.py"], "chore", load_map(SAMPLE))[0]
