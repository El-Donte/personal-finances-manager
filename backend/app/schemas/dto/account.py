from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.decimal_utils import quantize_money
from app.core.enums import AccountType
from app.core.utils import clean_name, normalize_amount_input


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Название счёта")
    account_type: AccountType = Field(..., description="Тип счёта")
    currency: Literal["RUB"] = Field(
        default="RUB",
        description="Валюта счёта (поддерживается только RUB)",
    )
    opening_balance: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        max_digits=14,
        decimal_places=2,
        description="Начальный остаток в RUB (если указан, создаётся операция opening_balance)",
    )
    opening_balance_date: date | None = Field(
        default=None,
        description="Дата начала учёта для начального остатка (по умолчанию — сегодня)"
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("opening_balance", mode="before")
    @classmethod
    def validate_opening_balance_type(cls, v: object) -> object:
        if v is None:
            return None
        return normalize_amount_input(v, allow_expression=False)

    @field_validator("opening_balance")
    @classmethod
    def validate_opening_balance(cls, v: Decimal | None) -> Decimal | None:
        return quantize_money(v) if v is not None else None


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    account_type: AccountType | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str | None) -> str | None:
        return clean_name(v) if v is not None else None

    @model_validator(mode="after")
    def validate_not_empty(self) -> Self:
        if self.name is None and self.account_type is None:
            raise ValueError("Необходимо передать хотя бы одно поле для обновления.")
        return self


class AccountRead(BaseModel):
    id: int
    name: str
    account_type: AccountType
    currency: str
    is_archived: bool
    balance: Decimal
    balance_as_of: date
    created_at: datetime
    updated_at: datetime

class AccountBalanceRead(BaseModel):
    account_id: int
    currency: str
    as_of_date: date
    balance: Decimal