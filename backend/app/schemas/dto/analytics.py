from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from app.core.enums import DynamicsGranularity
from app.schemas.dto.account import AccountRead
from app.schemas.dto.budget import BudgetPlanFactResponse
from app.schemas.dto.operation import OperationRead

PositiveAccountId = Annotated[int, Field(gt=0)]


class AnalyticsFilter(BaseModel):
    date_from: date | None = Field(
        default=None,
        description="Начало периода (включительно)",
    )
    date_to: date | None = Field(
        default=None,
        description="Конец периода (включительно)",
    )
    account_ids: list[PositiveAccountId] | None = Field(
        default=None,
        description="Фильтр по ID счетов (можно передать несколько)",
    )

    @field_validator("account_ids")
    @classmethod
    def normalize_account_ids(
        cls, value: list[int] | None
    ) -> list[int] | None:
        if not value:
            return None
        return list(dict.fromkeys(value))


class DynamicsFilter(AnalyticsFilter):
    granularity: DynamicsGranularity = Field(
        default=DynamicsGranularity.DAY,
        description="Гранулярность группировки: day, week или month",
    )


class DashboardFilter(AnalyticsFilter):
    as_of_date: date | None = Field(
        default=None,
        description="Дата расчёта остатков счетов (по умолчанию — текущая дата)",
    )
    recent_limit: int = Field(
        default=5,
        ge=1,
        le=50,
        description="Количество последних операций для отображения",
    )


class AnalyticsSummaryResponse(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    account_ids: list[int] | None = None
    income: Decimal
    expense: Decimal
    net_amount: Decimal
    has_data: bool


class CategoryShareItem(BaseModel):
    category_id: int
    category_name: str
    amount: Decimal
    share_percent: Decimal | None = None


class AnalyticsByCategoryResponse(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    account_ids: list[int] | None = None
    total_income: Decimal
    total_expense: Decimal
    income: list[CategoryShareItem]
    expense: list[CategoryShareItem]


class DynamicsPoint(BaseModel):
    period_start: date
    period_end: date
    income: Decimal
    expense: Decimal
    net_amount: Decimal


class AnalyticsDynamicsResponse(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    account_ids: list[int] | None = None
    granularity: DynamicsGranularity
    total_income: Decimal
    total_expense: Decimal
    net_amount: Decimal
    points: list[DynamicsPoint]


class DashboardResponse(BaseModel):
    summary: AnalyticsSummaryResponse
    total_balance: Decimal
    accounts: list[AccountRead]
    current_budget: BudgetPlanFactResponse | None = None
    recent_operations: list[OperationRead]
