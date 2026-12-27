from decimal import Decimal

import pytest

from app.core.exceptions import BusinessRuleError
from app.core.utils import normalize_amount_input, resolve_amount


def test_normalize_amount_input_rejects_bool() -> None:
    with pytest.raises(ValueError, match="числом"):
        normalize_amount_input(True)

    with pytest.raises(ValueError, match="арифметическим выражением"):
        normalize_amount_input(False, allow_expression=True)


def test_normalize_amount_input_converts_finite_float_and_rejects_non_finite() -> None:
    assert normalize_amount_input(100.5) == Decimal("100.5")

    with pytest.raises(ValueError, match="конечным"):
        normalize_amount_input(float("nan"))

    with pytest.raises(ValueError, match="конечным"):
        normalize_amount_input(float("inf"))


def test_normalize_amount_input_validates_decimal_and_passes_other_values() -> None:
    assert normalize_amount_input(Decimal("250.00")) == Decimal("250.00")
    assert normalize_amount_input("350+120") == "350+120"
    assert normalize_amount_input(500) == 500

    with pytest.raises(ValueError, match="конечным"):
        normalize_amount_input(Decimal("NaN"))


def test_resolve_amount_accepts_decimal_int_and_expression() -> None:
    assert resolve_amount(Decimal("150.555")) == Decimal("150.56")
    assert resolve_amount(200) == Decimal("200.00")
    assert resolve_amount("350+120+90") == Decimal("560.00")


def test_resolve_amount_can_disallow_string_expressions() -> None:
    with pytest.raises(BusinessRuleError) as exc_info:
        resolve_amount("350+120", allow_expression=False)
    assert exc_info.value.code == "INVALID_AMOUNT_EXPRESSION"


@pytest.mark.parametrize(
    ("bad_value", "expected_code"),
    [
        (True, "INVALID_AMOUNT_EXPRESSION"),
        (10.5, "INVALID_AMOUNT_EXPRESSION"),
        (Decimal("NaN"), "INVALID_AMOUNT_EXPRESSION"),
        (Decimal("0"), "AMOUNT_MUST_BE_POSITIVE"),
        (Decimal("-1e30"), "AMOUNT_MUST_BE_POSITIVE"),
        (Decimal("0.001"), "AMOUNT_MUST_BE_POSITIVE"),
        (Decimal("1000000000000.00"), "AMOUNT_TOO_LARGE"),
    ],
)
def test_resolve_amount_rejects_invalid_values(bad_value: object, expected_code: str) -> None:
    with pytest.raises(BusinessRuleError) as exc_info:
        resolve_amount(bad_value)  # type: ignore[arg-type]
    assert exc_info.value.code == expected_code
