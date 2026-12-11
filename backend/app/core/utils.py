import math
from decimal import Decimal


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
