from pipelines.common import validate_cnpj


def test_validate_cnpj_valid():
    assert validate_cnpj("09296295000160") == "09296295000160"


def test_validate_cnpj_zero_pads():
    assert validate_cnpj("9296295000160") == "09296295000160"


def test_validate_cnpj_rejects_bad_checksum():
    assert validate_cnpj("09296295000161") is None


def test_validate_cnpj_rejects_non_digits():
    assert validate_cnpj("abc") is None
