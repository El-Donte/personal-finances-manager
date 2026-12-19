from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import CategoryType, PeriodType
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import resolve_amount, validate_date_range
from app.models import BudgetFact, BudgetPeriod, BudgetPlan
from app.repositories.budget_repo import BudgetRepository
from app.schemas.dto.budget import (
    BudgetPeriodCreate,
    BudgetPeriodRead,
    BudgetPlanFactItem,
    BudgetPlanFactResponse,
    BudgetPlanRead,
    BudgetPlanUpsert,
)
from app.services.category_service import CategoryService

_MAX_EXECUTION_PERCENT = Decimal("9999.99")


class BudgetService:
    def __init__(
        self,
        db: Session,
        repo: BudgetRepository,
        category_service: CategoryService,
    ) -> None:
        self.db = db
        self.repo = repo
        self.category_service = category_service

    @staticmethod
    def to_read(period: BudgetPeriod) -> BudgetPeriodRead:
        return BudgetPeriodRead(
            id=period.id,
            period_type=PeriodType(period.period_type),
            date_from=period.date_from,
            date_to=period.date_to,
            created_at=period.created_at,
        )

    @staticmethod
    def plan_to_read(
        plan: BudgetPlan,
        *,
        category_name: str | None = None,
    ) -> BudgetPlanRead:
        return BudgetPlanRead(
            id=plan.id,
            period_id=plan.period_id,
            category_id=plan.category_id,
            category_name=(
                category_name if category_name is not None else plan.category.name
            ),
            plan_type=CategoryType(plan.plan_type),
            planned_amount=plan.planned_amount,
            updated_at=plan.updated_at,
        )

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

    @staticmethod
    def _build_plan_fact_item(
            plan: BudgetPlan | None,
            fact: BudgetFact | None,
    ) -> BudgetPlanFactItem:
        if plan is None and fact is None:
            raise ValueError("План и факт не могут отсутствовать одновременно.")

        category_id = plan.category_id if plan is not None else fact.category_id  # type: ignore[union-attr]
        category_name = (
            plan.category.name if plan is not None else fact.category.name  # type: ignore[union-attr]
        )
        actual_amount = fact.actual_amount if fact is not None else ZERO_MONEY

        if plan is not None:
            planned_amount = plan.planned_amount
            variance_amount = (
                fact.variance_amount
                if fact is not None
                else quantize_money(planned_amount)
            )
            exceeded_amount = max(
                ZERO_MONEY,
                quantize_money(actual_amount - planned_amount),
            )
            is_exceeded = actual_amount > planned_amount
            execution_percent = (
                fact.execution_percent if fact is not None else ZERO_MONEY
            )
            return BudgetPlanFactItem(
                category_id=category_id,
                category_name=category_name,
                plan_id=plan.id,
                is_planned=True,
                planned_amount=planned_amount,
                actual_amount=actual_amount,
                variance_amount=variance_amount,
                exceeded_amount=exceeded_amount,
                is_exceeded=is_exceeded,
                execution_percent=execution_percent,
            )

        return BudgetPlanFactItem(
            category_id=category_id,
            category_name=category_name,
            plan_id=None,
            is_planned=False,
            planned_amount=None,
            actual_amount=actual_amount,
            variance_amount=None,
            exceeded_amount=ZERO_MONEY,
            is_exceeded=False,
            execution_percent=None,
        )

    def _get_existing_period(self, period_id: int) -> BudgetPeriod:
        period = self.repo.get_period_by_id(period_id)
        if period is None:
            raise NotFoundError(
                code="PERIOD_NOT_FOUND",
                message=f"Период с идентификатором {period_id} не найден.",
            )
        return period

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

    def upsert_plan(
        self,
        period_id: int,
        data: BudgetPlanUpsert,
    ) -> BudgetPlanRead:
        period = self._get_existing_period(period_id)
        category = self.category_service.ensure_usable_category(
            data.category_id,
            CategoryType.EXPENSE,
        )
        category_name = category.name
        planned_amount = resolve_amount(data.planned_amount, allow_expression=False)

        try:
            plan = self.repo.upsert_plan(
                period_id=period.id,
                category_id=category.id,
                plan_type=CategoryType.EXPENSE.value,
                planned_amount=planned_amount,
            )
            self.db.flush()
            self._recalculate_fact(period=period, category_id=category.id)
            self.db.commit()
            self.db.refresh(plan)
        except Exception:
            self.db.rollback()
            raise

        return self.plan_to_read(plan, category_name=category_name)

    def delete_plan(self, period_id: int, category_id: int) -> None:
        period = self._get_existing_period(period_id)
        plan = self.repo.get_plan(period_id=period.id, category_id=category_id)
        if plan is None:
            raise NotFoundError(
                code="BUDGET_PLAN_NOT_FOUND",
                message=(
                    f"Лимит бюджета для категории {category_id} "
                    f"в периоде {period_id} не найден."
                ),
            )

        try:
            self.repo.delete_plan(plan)
            self.db.flush()
            self._recalculate_fact(period=period, category_id=category_id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def list_periods(
        self,
        period_type: PeriodType | None = None,
    ) -> list[BudgetPeriodRead]:
        raw_period_type = period_type.value if period_type is not None else None
        periods = self.repo.list_periods(raw_period_type)
        return [self.to_read(period) for period in periods]

    def list_plans(self, period_id: int) -> list[BudgetPlanRead]:
        period = self._get_existing_period(period_id)
        plans = self.repo.list_plans_by_period(period.id)
        return [self.plan_to_read(plan) for plan in plans]

    def get_plan_fact(self, period_id: int) -> BudgetPlanFactResponse:
        period = self._get_existing_period(period_id)
        plans = self.repo.list_plans_by_period(period.id)
        facts = self.repo.list_facts_by_period(period.id)

        plans_by_cat = {plan.category_id: plan for plan in plans}
        facts_by_cat = {fact.category_id: fact for fact in facts}
        all_category_ids = set(plans_by_cat) | set(facts_by_cat)

        items = [
            self._build_plan_fact_item(
                plan=plans_by_cat.get(cat_id),
                fact=facts_by_cat.get(cat_id),
            )
            for cat_id in all_category_ids
        ]
        items.sort(
            key=lambda item: (
                not item.is_planned,
                item.category_name.casefold(),
                item.category_id,
            )
        )

        total_planned = quantize_money(
            sum(
                (item.planned_amount for item in items if item.planned_amount is not None),
                ZERO_MONEY,
            )
        )
        total_actual = quantize_money(sum((item.actual_amount for item in items), ZERO_MONEY))
        total_exceeded = quantize_money(
            sum((item.exceeded_amount for item in items), ZERO_MONEY)
        )

        return BudgetPlanFactResponse(
            period=self.to_read(period),
            total_planned=total_planned,
            total_actual=total_actual,
            total_exceeded=total_exceeded,
            items=items,
        )

    def recalculate_for_operation(self, category_id: int, operation_date: date) -> None:
        periods = self.repo.find_periods_covering_date(operation_date)
        for period in periods:
            self._recalculate_fact(period=period, category_id=category_id)
