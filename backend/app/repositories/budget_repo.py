from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import OperationType
from app.models import BudgetFact, BudgetPeriod, BudgetPlan, FinancialOperation


class BudgetRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add_period(self, period: BudgetPeriod) -> BudgetPeriod:
        self.db.add(period)
        return period

    def get_period_by_id(self, period_id: int) -> BudgetPeriod | None:
        return self.db.get(BudgetPeriod, period_id)

    def get_period_by_bounds(self, date_from: date, date_to: date, period_type: str) -> BudgetPeriod | None:
        stmt = (
            select(BudgetPeriod)
            .where(BudgetPeriod.date_from == date_from,
                   BudgetPeriod.date_to == date_to,
                   BudgetPeriod.period_type == period_type
            )
        )

        return self.db.scalar(stmt)

    def list_periods(self, period_type: str | None = None) -> list[BudgetPeriod]:
        stmt = select(BudgetPeriod)

        if period_type is not None:
            stmt = stmt.where(BudgetPeriod.period_type == period_type)

        stmt = stmt.order_by(BudgetPeriod.date_from.desc(),
                             BudgetPeriod.date_to.desc(),
                             BudgetPeriod.id.desc())

        return list(self.db.scalars(stmt).all())

    def find_periods_covering_date(self, target_date: date) -> list[BudgetPeriod]:
        stmt = (
            select(BudgetPeriod)
            .where(BudgetPeriod.date_from <= target_date,
                   BudgetPeriod.date_to >= target_date)
            .order_by(BudgetPeriod.date_from.desc(),
                      BudgetPeriod.date_to.desc(),
                      BudgetPeriod.id.desc())
        )

        return list(self.db.scalars(stmt).all())

    def add_fact(self, fact: BudgetFact) -> BudgetFact:
        self.db.add(fact)
        return fact

    def delete_fact(self, fact: BudgetFact) -> None:
        self.db.delete(fact)

    def add_plan(self, plan: BudgetPlan) -> BudgetPlan:
        self.db.add(plan)
        return plan

    def delete_plan(self, plan: BudgetPlan) -> None:
        self.db.delete(plan)

    def get_plan(self, period_id: int, category_id: int) -> BudgetPlan | None:
        stmt = (
            select(BudgetPlan)
            .options(joinedload(BudgetPlan.category))
            .where(
                BudgetPlan.period_id == period_id,
                BudgetPlan.category_id == category_id,
            )
        )
        return self.db.scalar(stmt)

    def list_plans_by_period(self, period_id: int) -> list[BudgetPlan]:
        stmt = (
            select(BudgetPlan)
            .options(joinedload(BudgetPlan.category))
            .where(BudgetPlan.period_id == period_id)
            .order_by(BudgetPlan.category_id.asc(), BudgetPlan.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def upsert_plan(
        self,
        *,
        period_id: int,
        category_id: int,
        plan_type: str,
        planned_amount: Decimal,
    ) -> BudgetPlan:
        plan = self.get_plan(period_id, category_id)
        if plan is None:
            plan = BudgetPlan(
                period_id=period_id,
                category_id=category_id,
                plan_type=plan_type,
                planned_amount=planned_amount,
            )
            self.db.add(plan)
        else:
            plan.plan_type = plan_type
            plan.planned_amount = planned_amount
        return plan

    def get_fact(self, period_id: int, category_id: int) -> BudgetFact | None:
        stmt = select(BudgetFact).where(
            BudgetFact.period_id == period_id,
            BudgetFact.category_id == category_id,
        )
        return self.db.scalar(stmt)

    def list_facts_by_period(self, period_id: int) -> list[BudgetFact]:
        stmt = (
            select(BudgetFact)
            .options(joinedload(BudgetFact.category))
            .where(BudgetFact.period_id == period_id)
            .order_by(BudgetFact.category_id.asc(), BudgetFact.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def upsert_fact(
        self,
        *,
        period_id: int,
        category_id: int,
        plan_id: int | None,
        actual_amount: Decimal,
        variance_amount: Decimal | None,
        execution_percent: Decimal | None,
        calculated_at: datetime | None = None,
    ) -> BudgetFact:
        fact = self.get_fact(period_id, category_id)
        now = calculated_at or datetime.now(timezone.utc)
        if fact is None:
            fact = BudgetFact(
                period_id=period_id,
                category_id=category_id,
                plan_id=plan_id,
                actual_amount=actual_amount,
                variance_amount=variance_amount,
                execution_percent=execution_percent,
                calculated_at=now,
            )
            self.db.add(fact)
        else:
            fact.plan_id = plan_id
            fact.actual_amount = actual_amount
            fact.variance_amount = variance_amount
            fact.execution_percent = execution_percent
            fact.calculated_at = now
        return fact

    def sum_expenses_by_category(
        self,
        category_id: int,
        date_from: date,
        date_to: date,
    ) -> Decimal:
        stmt = select(
            func.coalesce(func.sum(FinancialOperation.amount), ZERO_MONEY)
        ).where(
            FinancialOperation.operation_type == OperationType.EXPENSE.value,
            FinancialOperation.category_id == category_id,
            FinancialOperation.operation_date >= date_from,
            FinancialOperation.operation_date <= date_to,
        )
        raw_total = self.db.scalar(stmt)
        if raw_total is None:
            return ZERO_MONEY
        total = raw_total if isinstance(raw_total, Decimal) else Decimal(str(raw_total))
        return quantize_money(total)

    def sum_expenses_by_categories_in_range(
        self,
        date_from: date,
        date_to: date,
    ) -> dict[int, Decimal]:
        stmt = (
            select(
                FinancialOperation.category_id,
                func.coalesce(func.sum(FinancialOperation.amount), ZERO_MONEY),
            )
            .where(
                FinancialOperation.operation_type == OperationType.EXPENSE.value,
                FinancialOperation.category_id.is_not(None),
                FinancialOperation.operation_date >= date_from,
                FinancialOperation.operation_date <= date_to,
            )
            .group_by(FinancialOperation.category_id)
        )
        rows = self.db.execute(stmt).all()
        result: dict[int, Decimal] = {}
        for cat_id, raw_total in rows:
            if cat_id is None:
                continue
            total = (
                raw_total if isinstance(raw_total, Decimal) else Decimal(str(raw_total))
            )
            result[cat_id] = quantize_money(total)
        return result