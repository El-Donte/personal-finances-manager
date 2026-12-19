from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.decimal_utils import quantize_money
from app.core.enums import CategoryType, PeriodType
from app.core.utils import normalize_amount_input


class BudgetPeriodCreate(BaseModel):
    period_type: PeriodType = Field(..., description="Тип периода")
    date_from: date = Field(..., description="Дата начала периода")
    date_to: date = Field(..., description="Дата окончания периода")

    @model_validator(mode="after")
    def validate_period_date(self) -> Self:
        if self.date_to < self.date_from:
            raise ValueError("Дата начала не может быть позже даты конца")
        return self


class BudgetPeriodRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    period_type: PeriodType
    date_from: date
    date_to: date
    created_at: datetime


class BudgetPlanUpsert(BaseModel):
    category_id: int = Field(
        ..., gt=0, description="ID активной расходной категории"
    )
    planned_amount: Decimal = Field(
        ...,
        gt=Decimal("0.00"),
        max_digits=14,
        decimal_places=2,
        description="Плановый лимит расхода в RUB",
    )

    @field_validator("planned_amount", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        return normalize_amount_input(v, allow_expression=False)

    @field_validator("planned_amount")
    @classmethod
    def validate_planned_amount(cls, v: Decimal) -> Decimal:
        result = quantize_money(v)
        if result <= Decimal("0.00"):
            raise ValueError("Лимит бюджета должен быть больше нуля.")
        return result


class BudgetPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    period_id: int
    category_id: int
    category_name: str
    plan_type: CategoryType
    planned_amount: Decimal
    updated_at: datetime


class BudgetPlanFactItem(BaseModel):
    category_id: int
    category_name: str
    plan_id: int | None
    is_planned: bool
    planned_amount: Decimal | None
    actual_amount: Decimal
    variance_amount: Decimal | None
    exceeded_amount: Decimal
    is_exceeded: bool
    execution_percent: Decimal | None


class BudgetPlanFactResponse(BaseModel):
    period: BudgetPeriodRead
    total_planned: Decimal
    total_actual: Decimal
    total_exceeded: Decimal
    items: list[BudgetPlanFactItem]
