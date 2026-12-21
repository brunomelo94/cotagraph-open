"""Builds CGU-shaped ZIPs from the committed UTF-8 fixtures, re-encoded to latin-1 like the real file."""
from __future__ import annotations

import zipfile
from pathlib import Path

from tests.conftest import FIXTURES

CGU_FIXTURES = FIXTURES / "cgu"
PAYMENTS_FIXTURE = CGU_FIXTURES / "EmendasParlamentares_PorFavorecido.csv"
AMENDMENTS_FIXTURE = CGU_FIXTURES / "EmendasParlamentares.csv"
CONVENIOS_FIXTURE = CGU_FIXTURES / "EmendasParlamentares_Convenios.csv"


def fixture_text(path: Path = PAYMENTS_FIXTURE) -> str:
    return path.read_text(encoding="utf-8")


def payments_without(*data_lines: int) -> str:
    """The payments fixture minus the given 1-based data lines (the header is line 0)."""
    lines = fixture_text().splitlines(keepends=True)
    return "".join(line for n, line in enumerate(lines) if n not in data_lines)


def make_cgu_zip(tmp_path: Path, *, payments: str | None = None, amendments: str | None = None,
                 convenios: str | None = None, name: str = "EmendasParlamentares.zip") -> Path:
    """payments / amendments / convenios: CSV text (default: the committed fixtures); members are written
    in latin-1."""
    payments = fixture_text(PAYMENTS_FIXTURE) if payments is None else payments
    amendments = fixture_text(AMENDMENTS_FIXTURE) if amendments is None else amendments
    convenios = fixture_text(CONVENIOS_FIXTURE) if convenios is None else convenios
    path = tmp_path / name
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("EmendasParlamentares_PorFavorecido.csv", payments.encode("latin-1"))
        zf.writestr("EmendasParlamentares.csv", amendments.encode("latin-1"))
        zf.writestr("EmendasParlamentares_Convenios.csv", convenios.encode("latin-1"))
    return path
