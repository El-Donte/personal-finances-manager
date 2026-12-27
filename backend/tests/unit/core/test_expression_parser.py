from decimal import Decimal

import pytest

from app.core.exceptions import BusinessRuleError
from app.services.expression_parser import evaluate_expression


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("350+120+90", Decimal("560.00")),
        ("100,50 * 2", Decimal("201.00")),
        ("(1500 + 350) / 2", Decimal("925.00")),
        ("10 ÷ 3", Decimal("3.33")),
        ("2 × 3,5", Decimal("7.00")),
    ],
)
def test_evaluate_expression_valid(expression: str, expected: Decimal) -> None:
    assert evaluate_expression(expression) == expected


def test_evaluate_expression_negative_huge_number_reports_must_be_positive() -> None:
    huge_negative = "-1" + "0" * 30
    with pytest.raises(BusinessRuleError) as exc_info:
        evaluate_expression(huge_negative)
    assert exc_info.value.code == "AMOUNT_MUST_BE_POSITIVE"


def test_evaluate_expression_rejects_division_by_zero_and_invalid_chars() -> None:
    with pytest.raises(BusinessRuleError) as exc_div:
        evaluate_expression("100 / (5 - 5)")
    assert exc_div.value.code == "DIVISION_BY_ZERO"

    with pytest.raises(BusinessRuleError) as exc_sci:
        evaluate_expression("1e2")
    assert exc_sci.value.code == "INVALID_AMOUNT_EXPRESSION"
