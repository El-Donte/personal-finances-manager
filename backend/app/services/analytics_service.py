import calendar
from datetime import date, timedelta
from decimal import Decimal

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import DynamicsGranularity, OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem
from app.core.utils import validate_date_range
from app.repositories.analytics_repo import AnalyticsRepository, CategoryTotalRow
from app.schemas.dto.analytics import (
    AnalyticsByCategoryResponse,
    AnalyticsDynamicsResponse,
    AnalyticsFilter,
    AnalyticsSummaryResponse,
    CategoryShareItem,
    DynamicsFilter,
    DynamicsPoint,
)


class AnalyticsService:
    def __init__(self, repo: AnalyticsRepository) -> None:
        self.repo = repo

    @staticmethod
    def _validate_account_ids(account_ids: list[int] | None) -> list[int] | None:
        if not account_ids:
            return None

        seen: set[int] = set()
        result: list[int] = []
        for acc_id in account_ids:
            if acc_id <= 0:
                raise BusinessRuleError(
                    code="INVALID_ACCOUNT_ID",
                    message="Идентификатор счёта должен быть положительным числом.",
                    details=[
                        ErrorDetailItem(
                            field="account_ids",
                            message=f"Некорректный ID счёта: {acc_id}.",
                        )
                    ],
                )
            if acc_id not in seen:
                seen.add(acc_id)
                result.append(acc_id)

        return result

    @staticmethod
    def _build_cat_share_items(
        rows: list[CategoryTotalRow],
        total: Decimal,
    ) -> list[CategoryShareItem]:
        items: list[CategoryShareItem] = [
            CategoryShareItem(
                category_id=row.category_id,
                category_name=row.category_name,
                amount=row.amount,
                share_percent=(
                    quantize_money((row.amount / total) * Decimal("100"))
                    if total > ZERO_MONEY
                    else None
                ),
            )
            for row in rows
        ]

        items.sort(
            key=lambda item: (
                -item.amount,
                item.category_name.casefold(),
                item.category_id,
            )
        )
        return items

    @staticmethod
    def _get_date_bounds(
        operation_date: date,
        granularity: DynamicsGranularity,
    ) -> tuple[date, date]:
        match granularity:
            case DynamicsGranularity.DAY:
                return operation_date, operation_date
            case DynamicsGranularity.WEEK:
                start_date = operation_date - timedelta(days=operation_date.weekday())
                return start_date, start_date + timedelta(days=6)
            case DynamicsGranularity.MONTH:
                last_date = calendar.monthrange(
                    operation_date.year,
                    operation_date.month,
                )[1]
                return operation_date.replace(day=1), operation_date.replace(day=last_date)

    def _normalize_filter(self, filters: AnalyticsFilter) -> AnalyticsFilter:
        validate_date_range(filters.date_from, filters.date_to)
        return filters.model_copy(
            update={"account_ids": self._validate_account_ids(filters.account_ids)}
        )

    def get_summary(self, filters: AnalyticsFilter) -> AnalyticsSummaryResponse:
        normalized = self._normalize_filter(filters)

        items = self.repo.get_totals_by_type(normalized)

        income = items[OperationType.INCOME.value]
        expense = items[OperationType.EXPENSE.value]
        net_amount = quantize_money(income - expense)

        return AnalyticsSummaryResponse(
            date_from=normalized.date_from,
            date_to=normalized.date_to,
            account_ids=normalized.account_ids,
            income=income,
            expense=expense,
            net_amount=net_amount,
            has_data=income > ZERO_MONEY or expense > ZERO_MONEY,
        )

    def get_by_category(self, filters: AnalyticsFilter) -> AnalyticsByCategoryResponse:
        normalized = self._normalize_filter(filters)

        rows = self.repo.get_totals_by_cat(normalized)

        income_rows: list[CategoryTotalRow] = []
        expense_rows: list[CategoryTotalRow] = []
        for row in rows:
            if row.operation_type == OperationType.INCOME.value:
                income_rows.append(row)
            elif row.operation_type == OperationType.EXPENSE.value:
                expense_rows.append(row)

        total_income = quantize_money(sum((row.amount for row in income_rows), ZERO_MONEY))
        total_expense = quantize_money(sum((row.amount for row in expense_rows), ZERO_MONEY))

        return AnalyticsByCategoryResponse(
            date_from=normalized.date_from,
            date_to=normalized.date_to,
            account_ids=normalized.account_ids,
            total_income=total_income,
            total_expense=total_expense,
            income=self._build_cat_share_items(income_rows, total_income),
            expense=self._build_cat_share_items(expense_rows, total_expense),
        )

    def get_dynamics(self, filters: DynamicsFilter) -> AnalyticsDynamicsResponse:
        validate_date_range(filters.date_from, filters.date_to)
        normalized = filters.model_copy(
            update={"account_ids": self._validate_account_ids(filters.account_ids)}
        )

        rows = self.repo.get_daily_totals(normalized)

        buckets: dict[tuple[date, date], list[Decimal]] = {}
        for row in rows:
            date_bounds = self._get_date_bounds(row.operation_date, normalized.granularity)
            totals = buckets.setdefault(date_bounds, [ZERO_MONEY, ZERO_MONEY])
            if row.operation_type == OperationType.INCOME.value:
                totals[0] = quantize_money(totals[0] + row.amount)
            elif row.operation_type == OperationType.EXPENSE.value:
                totals[1] = quantize_money(totals[1] + row.amount)

        points = [
            DynamicsPoint(
                period_start=start_date,
                period_end=end_date,
                income=income,
                expense=expense,
                net_amount=quantize_money(income - expense),
            )
            for (start_date, end_date), (income, expense) in sorted(buckets.items())
        ]

        total_income = quantize_money(sum((point.income for point in points), ZERO_MONEY))
        total_expense = quantize_money(sum((point.expense for point in points), ZERO_MONEY))

        return AnalyticsDynamicsResponse(
            date_from=normalized.date_from,
            date_to=normalized.date_to,
            account_ids=normalized.account_ids,
            granularity=normalized.granularity,
            total_income=total_income,
            total_expense=total_expense,
            net_amount=quantize_money(total_income - total_expense),
            points=points,
        )
