from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.enums import AccountType
from app.schemas.dto.account import AccountCreate


def test_account_create_defaults_currency_to_rub_and_accepts_rub() -> None:
    default_acc = AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    explicit_acc = AccountCreate(
        name="Наличные",
        account_type=AccountType.CASH,
        currency="RUB",
    )

    assert default_acc.currency == "RUB"
    assert explicit_acc.currency == "RUB"


@pytest.mark.parametrize("bad_currency", ["USD", "EUR", "rub", ""])
def test_account_create_rejects_non_rub_currency(bad_currency: str) -> None:
    with pytest.raises(ValidationError):
        AccountCreate(
            name="Валютный счёт",
            account_type=AccountType.BANK_CARD,
            currency=bad_currency,  # type: ignore[arg-type]
        )


def test_account_create_normalizes_opening_balance_input() -> None:
    acc_from_float = AccountCreate(
        name="Карта",
        account_type=AccountType.BANK_CARD,
        opening_balance=125.5,  # type: ignore[arg-type]
    )
    assert acc_from_float.opening_balance == Decimal("125.50")

    acc_none = AccountCreate(
        name="Пустой",
        account_type=AccountType.SAVINGS,
        opening_balance=None,
    )
    assert acc_none.opening_balance is None

    for bad_value in (True, float("nan"), float("inf"), Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(ValidationError):
            AccountCreate(
                name="Ошибка",
                account_type=AccountType.BANK_CARD,
                opening_balance=bad_value,  # type: ignore[arg-type]
            )
