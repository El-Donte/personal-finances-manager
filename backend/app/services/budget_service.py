from sqlalchemy.orm import Session

from app.core.enums import PeriodType
from app.core.exceptions import ConflictError, NotFoundError
from app.core.utils import validate_date_range
from app.models import BudgetPeriod
from app.repositories.budget_repo import BudgetRepository
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPeriodRead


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
