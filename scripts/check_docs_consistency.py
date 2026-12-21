#!/usr/bin/env python3
"""Automated documentation consistency check (stdlib only, Python 3.12+).

Checks:
  a. Every .md under docs/ except docs/archive/ is linked in docs/INDEX.md,
     and every path listed in docs/INDEX.md exists.
  b. Static frontmatter date checks for every doc with frontmatter: `updated:`
     parses as YYYY-MM-DD, is >= `created:` if present, and is not in the
     future. When `--base <ref>` is provided, every non-archive, non-ADR doc
     under docs/ changed in `git diff --name-only <base>...HEAD` whose body
     changed must also have its `updated:` line changed in `git diff -U0`
     (unless its frontmatter `updated:` date already matches today).
     ADRs are exempt from all git-date comparison.
  c. The Alembic head (highest NNN_ prefix in backend/alembic/versions)
     appears as "Current head: NNN" in docs/architecture/database_schema.md.
  d. Every Makefile target (lines matching ^[a-z][a-z0-9-]*:) is mentioned as
     `make <target>` in docs/infrastructure/local_dev.md (unless in
     INTERNAL_TARGETS_ALLOWLIST).
  e. ADR supersession/amendment symmetry: if ADR-X's text contains
     "supersedes ADR-Y" or "amends ADR-Y" (case-insensitive), ADR-Y must
     contain "superseded by ADR-X" or "amended by ADR-X".
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
ADR_DIR = DOCS_DIR / "architecture" / "adr"

# Internal helper Makefile targets that do not need to be documented in
# docs/infrastructure/local_dev.md. Currently empty — every Makefile target
# is user-facing and documented.
INTERNAL_TARGETS_ALLOWLIST: set[str] = set()

_INDEX_ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|", re.MULTILINE)
_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)
_FIELD_UPDATED_RE = re.compile(r"^updated:\s*(.*?)\s*$", re.MULTILINE)
_FIELD_CREATED_RE = re.compile(r"^created:\s*(.*?)\s*$", re.MULTILINE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UPDATED_DIFF_LINE_RE = re.compile(r"^updated:\s*")
_MIGRATION_RE = re.compile(r"^(\d{3})_.*\.py$")
_MAKEFILE_TARGET_RE = re.compile(r"^([a-z][a-z0-9-]*):", re.MULTILINE)
_ADR_ID_RE = re.compile(r"\b(ADR-\d{3})\b", re.IGNORECASE)
_FORWARD_CLAUSE_RE = re.compile(
    r"\b(?:supersedes|amends)\s+(ADR-\d{3}(?:(?:\s*,\s*|\s+and\s+|\s*\([^)]*\)\s*and\s*)ADR-\d{3})*)",
    re.IGNORECASE,
)
_BACKREF_CLAUSE_RE = re.compile(
    r"\b(?:superseded|amended)\s+by\s+(ADR-\d{3}(?:(?:\s*,\s*|\s+and\s+)ADR-\d{3})*)",
    re.IGNORECASE,
)


def check_index(docs_dir: Path = DOCS_DIR) -> list[str]:
    """Check (a): docs/INDEX.md completeness and path existence."""
    index_file = docs_dir / "INDEX.md"
    if not index_file.exists():
        return ["docs/INDEX.md does not exist"]

    text = index_file.read_text(encoding="utf-8")
    listed = {m.group(1).strip() for m in _INDEX_ROW_RE.finditer(text)}
    problems: list[str] = []

    for rel in sorted(listed):
        if not (docs_dir / rel).exists():
            problems.append(f"docs/INDEX.md lists missing path: docs/{rel}")

    for md_path in sorted(docs_dir.rglob("*.md")):
        rel_posix = md_path.relative_to(docs_dir).as_posix()
        if rel_posix.startswith("archive/"):
            continue
        if rel_posix not in listed:
            problems.append(f"docs/INDEX.md is missing doc: docs/{rel_posix}")

    return problems


def _current_date() -> date:
    return max(date.today(), datetime.now(timezone.utc).date())


def _parse_iso_date(raw: str) -> date | None:
    cleaned = raw.strip().strip("'\"")
    if not _ISO_DATE_RE.match(cleaned):
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _check_static_frontmatter_dates(docs_dir: Path, today: date) -> list[str]:
    problems: list[str] = []
    for md_path in sorted(docs_dir.rglob("*.md")):
        rel_docs = md_path.relative_to(docs_dir).as_posix()
        if rel_docs.startswith("archive/"):
            continue
        rel_repo = f"docs/{rel_docs}"
        text = md_path.read_text(encoding="utf-8")
        fm = _FRONTMATTER_RE.match(text)
        if not fm:
            continue

        fm_body = fm.group(1)
        updated_match = _FIELD_UPDATED_RE.search(fm_body)
        created_match = _FIELD_CREATED_RE.search(fm_body)

        if not updated_match:
            if not rel_docs.startswith("architecture/adr/"):
                problems.append(f"{rel_repo}: missing frontmatter 'updated:' date")
            continue

        updated_date = _parse_iso_date(updated_match.group(1))
        if updated_date is None:
            problems.append(
                f"{rel_repo}: frontmatter 'updated: {updated_match.group(1)}' is not a valid YYYY-MM-DD date"
            )
            continue

        if updated_date > today:
            problems.append(
                f"{rel_repo}: frontmatter updated: {updated_date} is in the future (> {today})"
            )

        if created_match:
            created_date = _parse_iso_date(created_match.group(1))
            if created_date is None:
                problems.append(
                    f"{rel_repo}: frontmatter 'created: {created_match.group(1)}' is not a valid YYYY-MM-DD date"
                )
            elif updated_date < created_date:
                problems.append(
                    f"{rel_repo}: frontmatter updated: {updated_date} < created: {created_date}"
                )

    return problems


def _check_diff_updated_dates(
    repo_root: Path, base_ref: str, today: date | None = None
) -> list[str]:
    diff_range = f"{base_ref}...HEAD"
    proc = subprocess.run(
        ["git", "diff", "--name-only", diff_range, "--", "docs/"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        return [f"git diff --name-only {diff_range} failed: {proc.stderr.strip()}"]

    ref_today = today if today is not None else _current_date()

    problems: list[str] = []
    for raw_line in proc.stdout.splitlines():
        rel_repo = raw_line.strip().replace("\\", "/")
        if not rel_repo.startswith("docs/") or not rel_repo.endswith(".md"):
            continue
        rel_docs = rel_repo.removeprefix("docs/")
        if rel_docs.startswith("archive/") or rel_docs.startswith("architecture/adr/"):
            continue
        doc_path = repo_root / rel_repo
        if not doc_path.exists():
            continue

        diff_proc = subprocess.run(
            ["git", "diff", "-U0", diff_range, "--", rel_repo],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if diff_proc.returncode != 0:
            problems.append(
                f"git diff -U0 {diff_range} -- {rel_repo} failed: {diff_proc.stderr.strip()}"
            )
            continue

        body_changed = False
        updated_changed = False
        for line in diff_proc.stdout.splitlines():
            if not line or line[0] not in ("+", "-") or line.startswith(("+++", "---")):
                continue
            content = line[1:]
            if _UPDATED_DIFF_LINE_RE.match(content):
                updated_changed = True
            else:
                body_changed = True

        if body_changed and not updated_changed:
            text = doc_path.read_text(encoding="utf-8")
            fm = _FRONTMATTER_RE.match(text)
            current_updated = None
            if fm:
                m = _FIELD_UPDATED_RE.search(fm.group(1))
                if m:
                    current_updated = _parse_iso_date(m.group(1))
            if current_updated != ref_today:
                problems.append(
                    f"{rel_repo}: doc body changed in {diff_range} without updating frontmatter 'updated:'"
                )

    return problems


def check_updated_dates(
    repo_root: Path = REPO_ROOT,
    base_ref: str | None = None,
    today: date | None = None,
) -> list[str]:
    """Check (b): static frontmatter date checks + optional diff-based check vs base_ref."""
    docs_dir = repo_root / "docs"
    if not docs_dir.exists():
        return []

    ref_today = today if today is not None else _current_date()
    problems = _check_static_frontmatter_dates(docs_dir, ref_today)
    if base_ref:
        problems.extend(_check_diff_updated_dates(repo_root, base_ref, today=ref_today))
    return problems


def check_alembic_head(repo_root: Path = REPO_ROOT) -> list[str]:
    """Check (c): Alembic head in backend/alembic/versions matches database_schema.md."""
    versions_dir = repo_root / "backend" / "alembic" / "versions"
    schema_doc = repo_root / "docs" / "architecture" / "database_schema.md"
    if not versions_dir.exists():
        return ["backend/alembic/versions directory does not exist"]
    if not schema_doc.exists():
        return ["docs/architecture/database_schema.md does not exist"]

    prefixes = [
        m.group(1)
        for p in versions_dir.iterdir()
        if p.is_file() and (m := _MIGRATION_RE.match(p.name))
    ]
    if not prefixes:
        return ["No NNN_*.py migrations found in backend/alembic/versions"]

    head = max(prefixes)
    text = schema_doc.read_text(encoding="utf-8")
    pattern = re.compile(rf"Current head:\s*\**{re.escape(head)}\**\b")
    if not pattern.search(text):
        return [
            f"docs/architecture/database_schema.md does not state 'Current head: {head}'"
        ]
    return []


def check_makefile_targets(repo_root: Path = REPO_ROOT) -> list[str]:
    """Check (d): every Makefile target is mentioned in docs/infrastructure/local_dev.md."""
    makefile = repo_root / "Makefile"
    local_dev = repo_root / "docs" / "infrastructure" / "local_dev.md"
    if not makefile.exists():
        return ["Makefile does not exist"]
    if not local_dev.exists():
        return ["docs/infrastructure/local_dev.md does not exist"]

    targets = [
        m.group(1)
        for m in _MAKEFILE_TARGET_RE.finditer(makefile.read_text(encoding="utf-8"))
        if m.group(1) not in INTERNAL_TARGETS_ALLOWLIST
    ]
    doc_text = local_dev.read_text(encoding="utf-8")
    problems: list[str] = []
    for t in targets:
        target_re = re.compile(rf"\bmake\s+{re.escape(t)}(?![\w-])")
        if not target_re.search(doc_text):
            problems.append(
                f"Makefile target '{t}' is not mentioned in docs/infrastructure/local_dev.md"
            )
    return problems


def _extract_backrefs(text: str) -> set[str]:
    refs: set[str] = set()
    for m in _BACKREF_CLAUSE_RE.finditer(text):
        for adr in _ADR_ID_RE.findall(m.group(1)):
            refs.add(adr.upper())
    return refs


def check_adr_supersession_symmetry(adr_dir: Path = ADR_DIR) -> list[str]:
    """Check (e): if ADR-X contains 'supersedes/amends ADR-Y', ADR-Y has 'superseded/amended by ADR-X'."""
    if not adr_dir.exists():
        return ["docs/architecture/adr directory does not exist"]

    adr_texts: dict[str, str] = {}
    for p in sorted(adr_dir.glob("ADR-*.md")):
        m = _ADR_ID_RE.match(p.name)
        if m:
            adr_texts[m.group(1).upper()] = p.read_text(encoding="utf-8")

    problems: list[str] = []
    for adr_x, text_x in sorted(adr_texts.items()):
        targets: set[str] = set()
        for clause in _FORWARD_CLAUSE_RE.finditer(text_x):
            for adr_y in _ADR_ID_RE.findall(clause.group(1)):
                y_id = adr_y.upper()
                if y_id != adr_x:
                    targets.add(y_id)
        for adr_y in sorted(targets):
            if adr_y not in adr_texts:
                problems.append(f"{adr_x} supersedes/amends {adr_y}, but {adr_y} does not exist")
                continue
            backrefs = _extract_backrefs(adr_texts[adr_y])
            if adr_x not in backrefs:
                problems.append(
                    f"{adr_x} states it supersedes/amends {adr_y}, but {adr_y} lacks "
                    f"'superseded by {adr_x}' or 'amended by {adr_x}'"
                )
    return problems


def run_all_checks(
    repo_root: Path = REPO_ROOT,
    base_ref: str | None = None,
) -> list[str]:
    docs_dir = repo_root / "docs"
    adr_dir = docs_dir / "architecture" / "adr"
    problems: list[str] = []
    problems.extend(check_index(docs_dir))
    problems.extend(check_updated_dates(repo_root, base_ref=base_ref))
    problems.extend(check_alembic_head(repo_root))
    problems.extend(check_makefile_targets(repo_root))
    problems.extend(check_adr_supersession_symmetry(adr_dir))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check documentation consistency.")
    parser.add_argument(
        "--base",
        dest="base_ref",
        default=None,
        help="Git base ref (e.g. origin/master) for diff-based frontmatter updated: check.",
    )
    args = parser.parse_args(argv)

    problems = run_all_checks(REPO_ROOT, base_ref=args.base_ref)
    if not problems:
        print("[docs-consistency] All checks passed.")
        return 0
    print(f"[docs-consistency] {len(problems)} problem(s) found:")
    for problem in problems:
        print(f"  - {problem}")
    return 1


if __name__ == "__main__":
    sys.exit(main())

