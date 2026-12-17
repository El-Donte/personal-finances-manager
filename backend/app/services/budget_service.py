from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import PeriodType
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import validate_date_range
from app.models import BudgetFact, BudgetPeriod, BudgetPlan
from app.repositories.budget_repo import BudgetRepository
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPeriodRead

_MAX_EXECUTION_PERCENT = Decimal("9999.99")


class BudgetService:
    def __init__(self, db: Session, repo: BudgetRepository) -> None:
        self.db = db
        self.repo = repo

    @staticmethod
    def to_read(period: BudgetPeriod) -> BudgetPeriodRead:
        return BudgetPeriodRead(
            id=period.id,
            period_type=PeriodType(period.period_type),
            date_from=period.date_from,
            date_to=period.date_to,
            created_at=period.created_at,
        )

    def _get_existing_period(self, period_id: int) -> BudgetPeriod:
        period = self.repo.get_period_by_id(period_id)
        if period is None:
            raise NotFoundError(
                code="PERIOD_NOT_FOUND",
                message=f"Период с идентификатором {period_id} не найден.",
            )
        return period

    @staticmethod
    def _compute_fact_metrics(
        actual_amount: Decimal,
        plan: BudgetPlan | None,
    ) -> tuple[int | None, Decimal | None, Decimal | None]:
        if plan is None:
            return None, None, None

        variance_amount = quantize_money(plan.planned_amount - actual_amount)
        raw_percent = (actual_amount / plan.planned_amount) * Decimal("100")
        execution_percent = min(quantize_money(raw_percent), _MAX_EXECUTION_PERCENT)
        return plan.id, variance_amount, execution_percent

    def _recalculate_fact(
        self,
        period: BudgetPeriod,
        category_id: int,
    ) -> BudgetFact | None:
        actual_amount = self.repo.sum_expenses_by_category(
            category_id=category_id,
            date_from=period.date_from,
            date_to=period.date_to,
        )
        plan = self.repo.get_plan(period_id=period.id, category_id=category_id)

        if plan is None and actual_amount == ZERO_MONEY:
            existing_fact = self.repo.get_fact(period.id, category_id)
            if existing_fact is not None:
                self.repo.delete_fact(existing_fact)
            return None

        plan_id, variance_amount, execution_percent = self._compute_fact_metrics(
            actual_amount=actual_amount,
            plan=plan,
        )
        return self.repo.upsert_fact(
            period_id=period.id,
            category_id=category_id,
            plan_id=plan_id,
            actual_amount=actual_amount,
            variance_amount=variance_amount,
            execution_percent=execution_percent,
        )

    def _initialize_period_facts(self, period: BudgetPeriod) -> None:
        expenses_by_category = self.repo.sum_expenses_by_categories_in_range(
            date_from=period.date_from,
            date_to=period.date_to,
        )
        for category_id, actual_amount in expenses_by_category.items():
            if actual_amount <= ZERO_MONEY:
                continue
            self.repo.upsert_fact(
                period_id=period.id,
                category_id=category_id,
                plan_id=None,
                actual_amount=actual_amount,
                variance_amount=None,
                execution_percent=None,
            )

    def create_period(self, data: BudgetPeriodCreate) -> BudgetPeriodRead:
        validate_date_range(data.date_from, data.date_to)

        clone = self.repo.get_period_by_bounds(
            date_from=data.date_from,
            date_to=data.date_to,
            period_type=data.period_type.value,
        )
        if clone is not None:
            raise ConflictError(
                code="PERIOD_ALREADY_EXISTS",
                message="Бюджет с таким типом периода и границами дат уже существует.",
            )

        period = BudgetPeriod(
            period_type=data.period_type.value,
            date_from=data.date_from,
            date_to=data.date_to,
        )

        try:
            self.repo.add_period(period)
            self.db.flush()
            self._initialize_period_facts(period)
            self.db.commit()
            self.db.refresh(period)
        except Exception:
            self.db.rollback()
            raise

        return self.to_read(period)

    def list_periods(
        self,
        period_type: PeriodType | None = None,
    ) -> list[BudgetPeriodRead]:
        raw_period_type = period_type.value if period_type is not None else None
        periods = self.repo.list_periods(raw_period_type)
        return [self.to_read(period) for period in periods]

    def recalculate_for_operation(self, category_id: int, operation_date: date) -> None:
        periods = self.repo.find_periods_covering_date(operation_date)
        for period in periods:
            self._recalculate_fact(period=period, category_id=category_id)
