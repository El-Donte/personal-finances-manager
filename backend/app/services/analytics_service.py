from decimal import Decimal

from sqlalchemy.engine import row

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem
from app.core.utils import validate_date_range
from app.repositories.analytics_repo import AnalyticsRepository, CategoryTotalRow
from app.schemas.dto.analytics import AnalyticsFilter, AnalyticsSummaryResponse, AnalyticsByCategoryResponse, \
    CategoryShareItem


class AnalyticsService:
    def __init__(self, repo: AnalyticsRepository):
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
    def _build_cat_share_items(rows: list[CategoryTotalRow], total: Decimal) -> list[CategoryShareItem]:
        items: list[CategoryShareItem] = [
            CategoryShareItem(
                category_id=row.category_id,
                category_name=row.category_name,
                amount=row.amount,
                share_percent=(
                    quantize_money((row.amount / total) * Decimal("100"))
                    if total > 0 else None
                ),
            )
            for row in rows
        ]

        items.sort(key=lambda item: (-item.amount, item.category_name, item.category_id))

        return items

    def get_summary(self, filters: AnalyticsFilter) -> AnalyticsSummaryResponse:
        validate_date_range(filters.date_from, filters.date_to)
        filters.account_ids = self._validate_account_ids(filters.account_ids)

        items = self.repo.get_totals_by_type(filters)

        income = items[OperationType.INCOME.value]
        expense = items[OperationType.EXPENSE.value]
        net_amount = quantize_money(income - expense)

        return AnalyticsSummaryResponse(
            date_from=filters.date_from,
            date_to=filters.date_to,
            account_ids=filters.account_ids,
            income=income,
            expense=expense,
            net_amount=net_amount,
            has_data= income > ZERO_MONEY or expense > ZERO_MONEY
        )

    def get_by_category(self, filters: AnalyticsFilter) -> AnalyticsByCategoryResponse:
        validate_date_range(filters.date_from, filters.date_to)
        filters.account_ids = self._validate_account_ids(filters.account_ids)

        rows = self.repo.get_totals_by_cat(filters)

        income_rows: list[CategoryTotalRow] = []
        expense_rows: list[CategoryTotalRow] = []
        for row in rows:
            if row.operation_type == OperationType.INCOME.value:
                income_rows.append(row)
            elif row.operation_type == OperationType.EXPENSE.value:
                expense_rows.append(row)

        total_income = quantize_money(sum(row.amount for row in income_rows), ZERO_MONEY)
        total_expense = quantize_money(sum(row.amount for row in expense_rows), ZERO_MONEY)

        return AnalyticsByCategoryResponse(
            date_from=filters.date_from,
            date_to=filters.date_to,
            account_ids=filters.account_ids,
            total_income=total_income,
            total_expense=total_expense,
            income=self._build_cat_share_items(income_rows, total_income),
            expense=self._build_cat_share_items(expense_rows, total_expense),
        )



