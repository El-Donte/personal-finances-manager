from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import ReconciliationStatus
from app.core.utils import normalize_comment, normalize_amount_input


class ReconciliationCreate(BaseModel):
    account_id: int = Field(..., gt=0, description="ID активного счёта")
    reconciliation_date: date = Field(..., description="Дата сверки")
    actual_balance: Decimal = Field(
        ...,
        max_digits=14,
        decimal_places=2,
        description="баланс"
    )
    note: str | None = Field(default=None, max_length=2000, description="Заметка")

    @field_validator("actual_balance", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        return normalize_amount_input(v, allow_expression=False)

    @field_validator("note")
    @classmethod
    def validate_comment(cls, v: str | None) -> str | None:
        return normalize_comment(v)

class ReconciliationFilter(BaseModel):
    account_id: int | None = Field(default=None, gt=0)
    status: ReconciliationStatus | None = None
    date_from: date | None = None
    date_to: date | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)

class ReconciliationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    account_name: str
    reconciliation_date: date
    calculated_balance: Decimal
    actual_balance: Decimal
    difference: Decimal
    status: ReconciliationStatus
    note: str | None
    created_at: datetime

class ReconciliationListResponse(BaseModel):
    total: int
    offset: int
    limit: int
    reconciliations: list[ReconciliationRead]

