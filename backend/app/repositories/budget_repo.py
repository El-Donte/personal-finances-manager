from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BudgetPeriod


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