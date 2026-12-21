#!/usr/bin/env python3
"""PostToolUse hook — remind about documentation drift.

Reads the hook payload on stdin. When Claude edits a source file that the docs
map (docs/process/documentation.md) covers, it prints a JSON object whose
additionalContext lists the docs that describe that code, so the agent updates
them in the same change.

It stays quiet for tests, docs and unmapped files: a reminder that fires on
every TDD cycle is a reminder that gets ignored. The hard guarantee is the git
commit-msg gate (scripts/check_doc_drift.py); this hook only surfaces the
question at the moment the gap is created. Exits 0 in every case.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

try:
    from docs_map import docs_for, load_map
except Exception:  # never break a tool call because the map is unreadable
    sys.exit(0)

MESSAGE = (
    "Documentation drift check: you changed {path}. Docs that describe this code: "
    "{docs}. Docs are the project's memory (docs/process/documentation.md): update "
    "whatever is now false in the same commit, bump their `updated:` date, and update "
    "docs/context/status.md when a step finishes or an ADR when a decision is made. "
    "The commit-msg gate will reject the commit otherwise, unless you add "
    "'Docs-Impact: none - <reason>'."
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    tool_input = payload.get("tool_input") or {}
    tool_response = payload.get("tool_response") or {}
    path = tool_input.get("file_path") or tool_response.get("filePath") or ""
    if not path:
        return 0

    try:
        docs = docs_for(path, load_map())
    except Exception:
        return 0
    if not docs:
        return 0

    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": MESSAGE.format(path=path, docs=", ".join(docs)),
        }
    }, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
