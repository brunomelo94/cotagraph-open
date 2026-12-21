"""Guard: .agents/skills (Codex/Antigravity) must be a byte-identical copy of .claude/skills."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docs_map import REPO_ROOT, load_map  # noqa: E402

CLAUDE_SKILLS = REPO_ROOT / ".claude" / "skills"
AGENTS_SKILLS = REPO_ROOT / ".agents" / "skills"


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_agents_skills_mirror_claude_skills_byte_for_byte():
    claude, agents = _tree(CLAUDE_SKILLS), _tree(AGENTS_SKILLS)
    assert claude, ".claude/skills is empty"
    missing = sorted(set(claude) - set(agents))
    extra = sorted(set(agents) - set(claude))
    differing = sorted(f for f in set(claude) & set(agents) if claude[f] != agents[f])
    assert not (missing or extra or differing), (
        f"mirror drift; missing in .agents/skills: {missing}; "
        f"only in .agents/skills: {extra}; content differs: {differing}"
    )


def test_every_skill_has_skill_md_in_both_copies():
    for root in (CLAUDE_SKILLS, AGENTS_SKILLS):
        for skill in sorted(p for p in root.iterdir() if p.is_dir()):
            assert (skill / "SKILL.md").is_file(), f"{skill} has no SKILL.md"


def test_docs_map_covers_agents_mirror():
    rows = dict(load_map())
    assert rows.get(".agents/*") == ["docs/process/claude_code_setup.md"]
