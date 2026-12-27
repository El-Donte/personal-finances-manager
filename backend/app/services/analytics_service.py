from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem
from app.core.utils import validate_date_range
from app.repositories.analytics_repo import AnalyticsRepository
from app.schemas.dto.analytics import AnalyticsFilter, AnalyticsSummaryResponse, AnalyticsByCategoryResponse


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

        return account_ids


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
