from datetime import date, datetime
from typing import Self

from pydantic import Field, BaseModel, model_validator, ConfigDict

from app.core.enums import PeriodType


class BudgetPeriodCreate(BaseModel):
    period_type: PeriodType = Field(..., description="тип периода")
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