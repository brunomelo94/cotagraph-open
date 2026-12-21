"""Shared parser for the docs map in docs/process/documentation.md.

The map is the single source of truth for "which docs describe which code".
Both the Claude Code PostToolUse reminder and the git commit-msg gate import
this module so the two can never disagree.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAP_FILE = REPO_ROOT / "docs" / "process" / "documentation.md"

_START = "<!-- docs-map:start -->"
_END = "<!-- docs-map:end -->"
_TEST_MARKERS = re.compile(
    r"(^|/)tests?/|(^|/)test_[^/]*$|(^|/)conftest\.py$|\.(spec|test)\.[jt]sx?$"
)
_TOP_LEVEL_DIRS = ("backend/", "frontend/", "ingestion/", "docs/", "scripts/", ".claude/")


def _doc_path(raw: str) -> str:
    """Resolve a doc cell to a repo-relative path (docs/ is the default root)."""
    return raw if raw.startswith(_TOP_LEVEL_DIRS) else f"docs/{raw}"


def load_map(text: str | None = None) -> list[tuple[str, list[str]]]:
    """Return [(source_glob, [repo-relative doc paths])] from the markdown table."""
    if text is None:
        text = MAP_FILE.read_text(encoding="utf-8")
    try:
        block = text.split(_START, 1)[1].split(_END, 1)[0]
    except IndexError:
        return []
    rows: list[tuple[str, list[str]]] = []
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 2 or not cells[0].startswith("`"):
            continue
        glob = cells[0].strip("`")
        docs = [_doc_path(d.strip().strip("`")) for d in cells[1].split(",") if d.strip()]
        rows.append((glob, docs))
    return rows


def normalize(path: str) -> str:
    """Repo-relative POSIX path; absolute paths inside the repo are relativized."""
    p = path.replace("\\", "/")
    root = str(REPO_ROOT).replace("\\", "/")
    if p.lower().startswith(root.lower() + "/"):
        p = p[len(root) + 1:]
    return p[2:] if p.startswith("./") else p


def is_test(path: str) -> bool:
    return bool(_TEST_MARKERS.search(path))


def docs_for(path: str, rows: list[tuple[str, list[str]]]) -> list[str]:
    """Docs mapped to a single source path (empty for tests and unmapped files)."""
    p = normalize(path)
    if is_test(p) or p.startswith("docs/"):
        return []
    found: list[str] = []
    for glob, docs in rows:
        if fnmatch.fnmatch(p, glob):
            found.extend(d for d in docs if d not in found)
    return found
