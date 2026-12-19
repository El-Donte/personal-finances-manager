import math
from datetime import date
from decimal import Decimal, InvalidOperation

from app.core.decimal_utils import MAX_AMOUNT, ZERO_MONEY, quantize_money
from app.core.exceptions import BusinessRuleError, ErrorDetailItem


def clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Название не может быть пустым")
    return cleaned


def normalize_comment(comment: str | None) -> str | None:
    if comment is None:
        return None
    comment = comment.strip()
    return comment or None


def normalize_amount_input(
    value: object,
    *,
    allow_expression: bool = False,
) -> object:
    if isinstance(value, bool):
        message = (
            "Сумма должна быть числом или арифметическим выражением."
            if allow_expression
            else "Сумма должна быть числом."
        )
        raise ValueError(message)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Сумма должна быть конечным числом.")
        return Decimal(str(value))
    if isinstance(value, Decimal) and not value.is_finite():
        raise ValueError("Сумма должна быть конечным числом.")
    return value


def amount_error(code: str, message: str) -> BusinessRuleError:
    return BusinessRuleError(
        code=code,
        message=message,
        details=[ErrorDetailItem(field="amount", message=message)],
    )


def resolve_amount(
    amount: Decimal | str | int,
    *,
    allow_expression: bool = True,
) -> Decimal:
    invalid_type_msg = (
        "Сумма должна быть числом или арифметическим выражением."
        if allow_expression
        else "Сумма должна быть числом."
    )

    if isinstance(amount, bool):
        raise amount_error("INVALID_AMOUNT_EXPRESSION", invalid_type_msg)

    if isinstance(amount, str):
        if not allow_expression:
            raise amount_error("INVALID_AMOUNT_EXPRESSION", invalid_type_msg)
        from app.services.expression_parser import evaluate_expression

        return evaluate_expression(amount, allow_zero=False, field="amount")

    if isinstance(amount, int):
        amount = Decimal(amount)

    if not isinstance(amount, Decimal):
        raise amount_error("INVALID_AMOUNT_EXPRESSION", invalid_type_msg)

    if not amount.is_finite():
        raise amount_error(
            "INVALID_AMOUNT_EXPRESSION",
            "Сумма операции выходит за допустимые пределы.",
        )

    if amount <= ZERO_MONEY:
        raise amount_error(
            "AMOUNT_MUST_BE_POSITIVE",
            "Сумма операции должна быть больше нуля.",
        )

    if amount > MAX_AMOUNT:
        raise amount_error(
            "AMOUNT_TOO_LARGE",
            f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
        )

    try:
        result = quantize_money(amount)
    except InvalidOperation as exc:
        raise amount_error(
            "AMOUNT_TOO_LARGE",
            f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
        ) from exc

    if result <= ZERO_MONEY:
        raise amount_error(
            "AMOUNT_MUST_BE_POSITIVE",
            "Сумма операции должна быть больше нуля.",
        )

    if result > MAX_AMOUNT:
        raise amount_error(
            "AMOUNT_TOO_LARGE",
            f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
        )

    return result


def validate_date_range(date_from: date | None, date_to: date | None) -> None:
    if (
        date_from is not None
        and date_to is not None
        and date_to < date_from
    ):
        raise BusinessRuleError(
            code="INVALID_DATE_RANGE",
            message="Дата окончания периода не может быть раньше даты начала.",
            details=[
                ErrorDetailItem(
                    field="date_to",
                    message="Укажите дату окончания не раньше даты начала.",
                )
            ],
        )
