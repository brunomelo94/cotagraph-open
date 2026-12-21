"""normalize.parse_brl_comma: the CGU files' decimal-comma reais (spec P2, Controller ruling R2-6)."""
from decimal import Decimal

import pytest

from pipelines.normalize import parse_brl_comma


@pytest.mark.parametrize("raw, expected", [
    ("87976,25", "87976.25"),
    ("-41,9", "-41.90"),
    ("1.234.567,89", "1234567.89"),
    ("12", "12.00"),
    ("0", "0.00"),
    ("-3", "-3.00"),
    ("1.234", "1234.00"),
    (" 250000,50 ", "250000.50"),
])
def test_parses_signed_decimal_comma_values(raw, expected):
    assert parse_brl_comma(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_blank_is_none(raw):
    assert parse_brl_comma(raw) is None


@pytest.mark.parametrize("raw", ["1200.50", "1,234.56", "12,345", "1.23,45", "abc", "--1", "1 234,00", "R$ 10,00"])
def test_rejects_dot_decimal_and_garbage(raw):
    with pytest.raises(ValueError):
        parse_brl_comma(raw)
