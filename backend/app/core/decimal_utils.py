from decimal import ROUND_HALF_UP, Decimal

MONEY_QUANT = Decimal("0.01")
ZERO_MONEY = Decimal("0.00")
MAX_AMOUNT = Decimal("999999999999.99")


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
