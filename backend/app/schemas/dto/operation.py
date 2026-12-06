from decimal import Decimal

from pydantic import BaseModel, Field


class EvaluateAmountRequest(BaseModel):
    expression: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Число или арифметическое выражение",
        examples=["1500 + 350 * 2"],
    )

class EvaluateAmount(BaseModel):
    amount: Decimal