"""Shared helpers for ingestion pipelines."""


def validate_cnpj(raw: str) -> str | None:
    """Zero-pad and validate CNPJ checksum. Returns 14-digit string or None."""
    digits = raw.strip().zfill(14)
    if len(digits) != 14 or not digits.isdigit():
        return None
    weights1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    s = sum(int(digits[i]) * weights1[i] for i in range(12))
    d1 = 11 - (s % 11)
    d1 = 0 if d1 >= 10 else d1
    if int(digits[12]) != d1:
        return None
    weights2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    s = sum(int(digits[i]) * weights2[i] for i in range(13))
    d2 = 11 - (s % 11)
    d2 = 0 if d2 >= 10 else d2
    if int(digits[13]) != d2:
        return None
    return digits
