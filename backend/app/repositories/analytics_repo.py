from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select, func, ColumnElement
from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import OperationType
from app.models import FinancialOperation, Category
from app.schemas.dto.analytics import AnalyticsFilter

ANALYTICS_OPERATION_TYPES = (
    OperationType.INCOME.value,
    OperationType.EXPENSE.value,
)

@dataclass(frozen=True)
class CategoryTotalRow:
    category_id: int
    category_name: str
    operation_type: str
    amount: Decimal

@dataclass(frozen=True)
class DailyTotalRow:
    operation_date: date
    operation_type: str
    amount: Decimal


def _to_money(raw: object) -> Decimal:
    if raw is None:
        return ZERO_MONEY
    value = raw if isinstance(raw, Decimal) else Decimal(str(raw))
    return quantize_money(value)


class AnalyticsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _build_conditions(filters: AnalyticsFilter) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            FinancialOperation.operation_type.in_(ANALYTICS_OPERATION_TYPES),
        ]
        if filters.account_ids:
            conditions.append(FinancialOperation.account_id.in_(filters.account_ids))
        if filters.date_from is not None:
            conditions.append(FinancialOperation.operation_date >= filters.date_from)
        if filters.date_to is not None:
            conditions.append(FinancialOperation.operation_date <= filters.date_to)

        return conditions

    def get_totals_by_type(self, filters: AnalyticsFilter) -> dict[str, Decimal]:
        conditions = self._build_conditions(filters)
        stmt = (
            select(
                FinancialOperation.operation_type,
                func.coalesce(func.sum(FinancialOperation.amount), ZERO_MONEY)
            )
            .where(*conditions)
            .group_by(FinancialOperation.operation_type)
        )

        items = self.db.execute(stmt).all()
        result: dict[str, Decimal] = {
            OperationType.INCOME.value: ZERO_MONEY,
            OperationType.EXPENSE.value: ZERO_MONEY,
        }

        for op_type, raw_total in items:
            result[op_type] = _to_money(raw_total)

        return result

    def get_totals_by_cat(self, filters: AnalyticsFilter) ->  list[CategoryTotalRow]:
        conditions = self._build_conditions(filters)
        stmt = (
            select(
                Category.id,
                Category.name,
                FinancialOperation.operation_type,
                func.coalesce(func.sum(FinancialOperation.amount), ZERO_MONEY)
            )
            .join(Category, Category.id == FinancialOperation.category_id)
            .where(*conditions)
            .group_by(
                Category.id,
                Category.name,
                FinancialOperation.operation_type
            )
        )

        items = self.db.execute(stmt).all()
        return [
            CategoryTotalRow(
                category_id=category_id,
                category_name=category_name,
                operation_type=operation_type,
                amount=_to_money(raw_total),
            )
            for category_id, category_name, operation_type, raw_total in items
        ]

    def get_daily_totals(self, filters: AnalyticsFilter) -> list[DailyTotalRow]:
        conditions = self._build_conditions(filters)
        stmt = (
            select(
                FinancialOperation.operation_date,
                FinancialOperation.operation_type,
                func.coalesce(func.sum(FinancialOperation.amount), ZERO_MONEY)
            )
            .where(*conditions)
            .group_by(FinancialOperation.operation_date, FinancialOperation.operation_type)
            .order_by(
                FinancialOperation.operation_date.asc(),
                FinancialOperation.operation_type.asc()
            )
        )

        items = self.db.execute(stmt).all()

        return [
            DailyTotalRow(
                operation_date=op_date,
                operation_type=op_type,
                amount=_to_money(raw_total),
            )
            for op_date, op_type, raw_total in items
        ]

