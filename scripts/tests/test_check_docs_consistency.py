"""Tests for scripts/check_docs_consistency.py."""

from __future__ import annotations

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from check_docs_consistency import (  # noqa: E402
    _current_date,
    check_adr_supersession_symmetry,
    check_alembic_head,
    check_index,
    check_makefile_targets,
    check_updated_dates,
)


def test_check_index_detects_unlisted_and_missing_docs(tmp_path: Path):
    docs = tmp_path / "docs"
    (docs / "context").mkdir(parents=True)
    (docs / "archive").mkdir(parents=True)
    (docs / "AGENT_START_HERE.md").write_text("# Start\n", encoding="utf-8")
    (docs / "context" / "unlisted.md").write_text("# Unlisted\n", encoding="utf-8")
    (docs / "archive" / "ignored.md").write_text("# Archived\n", encoding="utf-8")
    (docs / "INDEX.md").write_text(
        "| File | Description |\n"
        "| --- | --- |\n"
        "| `AGENT_START_HERE.md` | Start |\n"
        "| `INDEX.md` | Index |\n"
        "| `context/missing.md` | Does not exist |\n",
        encoding="utf-8",
    )

    problems = check_index(docs)
    assert any("context/unlisted.md" in p for p in problems)
    assert any("context/missing.md" in p for p in problems)
    assert not any("archive/ignored.md" in p for p in problems)


def test_check_index_passes_when_all_docs_match(tmp_path: Path):
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    (docs / "AGENT_START_HERE.md").write_text("# Start\n", encoding="utf-8")
    (docs / "INDEX.md").write_text(
        "| File | Description |\n"
        "| --- | --- |\n"
        "| `AGENT_START_HERE.md` | Start |\n"
        "| `INDEX.md` | Index |\n",
        encoding="utf-8",
    )
    assert check_index(docs) == []


def test_check_updated_dates_static_validation(tmp_path: Path):
    docs = tmp_path / "docs"
    (docs / "architecture" / "adr").mkdir(parents=True)

    (docs / "valid.md").write_text(
        "---\ncreated: 2026-10-05\nupdated: 2026-10-27\n---\n# Valid\n",
        encoding="utf-8",
    )
    (docs / "bad_format.md").write_text(
        "---\nupdated: 2026-13-40\n---\n# Bad format\n",
        encoding="utf-8",
    )
    (docs / "before_created.md").write_text(
        "---\ncreated: 2026-10-10\nupdated: 2026-10-05\n---\n# Order\n",
        encoding="utf-8",
    )
    (docs / "future.md").write_text(
        "---\ncreated: 2026-10-05\nupdated: 2026-11-01\n---\n# Future\n",
        encoding="utf-8",
    )
    (docs / "architecture" / "adr" / "ADR-018-example.md").write_text(
        "---\ncreated: 2026-10-07\n---\n# ADR without updated\n",
        encoding="utf-8",
    )

    problems = check_updated_dates(tmp_path, today=date(2026, 10, 27))
    assert any("docs/bad_format.md" in p for p in problems)
    assert any("docs/before_created.md" in p for p in problems)
    assert any("docs/future.md" in p for p in problems)
    assert not any("docs/valid.md" in p for p in problems)
    assert not any("ADR-018-example.md" in p for p in problems)


def test_check_updated_dates_diff_against_base_ref(tmp_path: Path):
    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-b", "master")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test User")

    docs = tmp_path / "docs"
    adr_dir = docs / "architecture" / "adr"
    adr_dir.mkdir(parents=True)

    (docs / "body_only.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-05\n---\n# Title\n\nOriginal body.\n",
        encoding="utf-8",
    )
    (docs / "body_and_updated.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-05\n---\n# Title\n\nOriginal body.\n",
        encoding="utf-8",
    )
    (docs / "only_updated.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-05\n---\n# Title\n\nOriginal body.\n",
        encoding="utf-8",
    )
    (adr_dir / "ADR-001-test.md").write_text(
        "---\ncreated: 2026-04-07\nupdated: 2026-04-07\n---\n# ADR\n\nDecided.\n",
        encoding="utf-8",
    )

    git("add", ".")
    git("commit", "-m", "initial docs")

    git("checkout", "-b", "feature")
    (docs / "body_only.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-05\n---\n# Title\n\nModified body without bumping updated.\n",
        encoding="utf-8",
    )
    (docs / "body_and_updated.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-27\n---\n# Title\n\nModified body with bumped updated.\n",
        encoding="utf-8",
    )
    (docs / "only_updated.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-27\n---\n# Title\n\nOriginal body.\n",
        encoding="utf-8",
    )
    (adr_dir / "ADR-001-test.md").write_text(
        "---\ncreated: 2026-04-07\nupdated: 2026-04-07\n---\n# ADR\n\nAmended by ADR-002.\n\nDecided.\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "modify docs on feature branch")

    # Without base_ref, diff check does not run
    assert check_updated_dates(tmp_path, today=date(2026, 10, 27)) == []

    # With base_ref="master", only body_only.md is flagged
    problems = check_updated_dates(tmp_path, base_ref="master", today=date(2026, 10, 27))
    assert len(problems) == 1
    assert "docs/body_only.md" in problems[0]


def test_check_updated_dates_diff_passes_when_updated_already_matches_today(tmp_path: Path):
    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-b", "master")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test User")

    docs = tmp_path / "docs"
    docs.mkdir(parents=True)

    (docs / "same_day.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-27\n---\n# Title\n\nOriginal body.\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "initial docs on master today")

    git("checkout", "-b", "feature")
    (docs / "same_day.md").write_text(
        "---\ncreated: 2026-10-01\nupdated: 2026-10-27\n---\n# Title\n\nModified body on feature branch today.\n",
        encoding="utf-8",
    )
    git("add", ".")
    git("commit", "-m", "modify body on feature branch today")

    problems = check_updated_dates(tmp_path, base_ref="master", today=date(2026, 10, 27))
    assert problems == []


def test_check_updated_dates_resolves_current_date(tmp_path: Path):
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    cur = _current_date()
    (docs / "current.md").write_text(
        f"---\ncreated: 2026-01-01\nupdated: {cur.isoformat()}\n---\n# Current\n",
        encoding="utf-8",
    )
    future = cur + timedelta(days=1)
    (docs / "future.md").write_text(
        f"---\ncreated: 2026-01-01\nupdated: {future.isoformat()}\n---\n# Future\n",
        encoding="utf-8",
    )

    problems = check_updated_dates(tmp_path)
    assert not any("docs/current.md" in p for p in problems)
    assert any("docs/future.md" in p for p in problems)


def test_check_alembic_head_verifies_database_schema_doc(tmp_path: Path):
    versions = tmp_path / "backend" / "alembic" / "versions"
    versions.mkdir(parents=True)
    (versions / "001_init.py").write_text("", encoding="utf-8")
    (versions / "011_amendments_v2.py").write_text("", encoding="utf-8")

    schema_doc = tmp_path / "docs" / "architecture" / "database_schema.md"
    schema_doc.parent.mkdir(parents=True)
    schema_doc.write_text("Current head: 008.\n", encoding="utf-8")

    problems = check_alembic_head(tmp_path)
    assert len(problems) == 1
    assert "011" in problems[0]

    schema_doc.write_text("Current head: **011**.\n", encoding="utf-8")
    assert check_alembic_head(tmp_path) == []

    schema_doc.write_text("Current head: 011.\n", encoding="utf-8")
    assert check_alembic_head(tmp_path) == []


def test_check_makefile_targets_verifies_local_dev_doc(tmp_path: Path):
    (tmp_path / "Makefile").write_text(
        ".PHONY: up down hooks\n"
        "up:\n\tdocker compose up -d\n"
        "down:\n\tdocker compose down\n"
        "hooks:\n\tgit config core.hooksPath .githooks\n",
        encoding="utf-8",
    )
    local_dev = tmp_path / "docs" / "infrastructure" / "local_dev.md"
    local_dev.parent.mkdir(parents=True)
    local_dev.write_text("make up\nmake down\n", encoding="utf-8")

    problems = check_makefile_targets(tmp_path)
    assert len(problems) == 1
    assert "hooks" in problems[0]

    local_dev.write_text("make up\nmake down\nmake hooks\n", encoding="utf-8")
    assert check_makefile_targets(tmp_path) == []


def test_check_makefile_targets_test_frontend_does_not_satisfy_test(tmp_path: Path):
    (tmp_path / "Makefile").write_text(
        "test:\n\tdocker compose exec backend pytest -v\n"
        "test-frontend:\n\tcd frontend && npm test\n",
        encoding="utf-8",
    )
    local_dev = tmp_path / "docs" / "infrastructure" / "local_dev.md"
    local_dev.parent.mkdir(parents=True)
    local_dev.write_text("make test-frontend\n`test`\n", encoding="utf-8")

    problems = check_makefile_targets(tmp_path)
    assert len(problems) == 1
    assert "'test'" in problems[0]

    local_dev.write_text("make test\nmake test-frontend\n", encoding="utf-8")
    assert check_makefile_targets(tmp_path) == []


def test_check_adr_supersession_symmetry(tmp_path: Path):
    adr_dir = tmp_path / "docs" / "architecture" / "adr"
    adr_dir.mkdir(parents=True)
    (adr_dir / "ADR-010-old.md").write_text("# ADR-010\n\n## Status\n\nDecided\n", encoding="utf-8")
    (adr_dir / "ADR-011-mid.md").write_text(
        "# ADR-011\n\n## Status\n\nSuperseded by ADR-018 (2026-10-07).\n",
        encoding="utf-8",
    )
    (adr_dir / "ADR-018-new.md").write_text(
        "# ADR-018\n\n## Status\n\nDecided. Supersedes ADR-010 and Supersedes ADR-011.\n",
        encoding="utf-8",
    )

    problems = check_adr_supersession_symmetry(adr_dir)
    assert len(problems) == 1
    assert "ADR-010" in problems[0]
    assert "ADR-018" in problems[0]

    (adr_dir / "ADR-010-old.md").write_text(
        "# ADR-010\n\n## Status\n\nAmended by ADR-018.\n",
        encoding="utf-8",
    )
    assert check_adr_supersession_symmetry(adr_dir) == []


def test_check_adr_supersession_symmetry_amends_forward_clause(tmp_path: Path):
    adr_dir = tmp_path / "docs" / "architecture" / "adr"
    adr_dir.mkdir(parents=True)
    (adr_dir / "ADR-018-identity.md").write_text(
        "# ADR-018\n\n## Status\n\nDecided — 2026-10-07.\n",
        encoding="utf-8",
    )
    (adr_dir / "ADR-021-authors.md").write_text(
        "# ADR-021\n\n## Status\n\nDecided — 2026-10-08. Amends ADR-018.\n",
        encoding="utf-8",
    )

    problems = check_adr_supersession_symmetry(adr_dir)
    assert len(problems) == 1
    assert "ADR-021" in problems[0]
    assert "ADR-018" in problems[0]

    (adr_dir / "ADR-018-identity.md").write_text(
        "# ADR-018\n\n## Status\n\nAmended by ADR-021.\n\nDecided — 2026-10-07.\n",
        encoding="utf-8",
    )
    assert check_adr_supersession_symmetry(adr_dir) == []

