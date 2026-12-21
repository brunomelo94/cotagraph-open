#!/usr/bin/env python3
"""git commit-msg gate — reject commits that change mapped code without its docs.

Usage (from .githooks/commit-msg): check_doc_drift.py <commit-msg-file>

A commit passes when, for the staged source files that match the docs map in
docs/process/documentation.md, at least one of their mapped docs is staged
too — or when the message carries an explicit trailer:

    Docs-Impact: none — <reason>

Merge commits and commits that stage no mapped source are always allowed.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docs_map import REPO_ROOT, docs_for, load_map  # noqa: E402

_TRAILER = re.compile(r"^Docs-Impact:\s*none\s*[—–-]+\s*\S", re.IGNORECASE | re.MULTILINE)


def evaluate(staged: list[str], message: str, rows) -> tuple[bool, dict[str, list[str]]]:
    """Return (ok, {source: expected_docs}) for the given staged paths."""
    staged_set = set(staged)
    expected = {s: d for s in staged if (d := docs_for(s, rows))}
    if not expected or _TRAILER.search(message):
        return True, expected
    wanted = {doc for docs in expected.values() for doc in docs}
    return bool(wanted & staged_set), expected


def _staged_files() -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMRD"],
        capture_output=True, text=True, cwd=REPO_ROOT, check=True,
    ).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv: list[str]) -> int:
    git_dir = REPO_ROOT / ".git"
    if (git_dir / "MERGE_HEAD").exists():
        return 0
    message = Path(argv[1]).read_text(encoding="utf-8") if len(argv) > 1 else ""
    ok, expected = evaluate(_staged_files(), message, load_map())
    if ok:
        return 0
    print("\n[doc-drift] Commit rejected: source changed but none of its docs are staged.\n")
    for src, docs in expected.items():
        print(f"  {src}\n    -> {', '.join(docs)}")
    print(
        "\nUpdate the docs that are now false (see docs/process/documentation.md) and stage them,\n"
        "or, if nothing documented changed, add this trailer to the commit message:\n\n"
        "    Docs-Impact: none - <reason>\n"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
