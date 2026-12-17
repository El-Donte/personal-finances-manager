from sqlalchemy.orm import Session

from app.core.decimal_utils import MAX_AMOUNT, ZERO_MONEY, quantize_money
from app.core.enums import ReconciliationStatus
from app.core.exceptions import BusinessRuleError, ErrorDetailItem
from app.models import Reconciliation
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.schemas.dto.reconciliation import (
    ReconciliationCreate,
    ReconciliationFilter,
    ReconciliationListResponse,
    ReconciliationRead,
)
from app.services.account_service import AccountService


class ReconciliationService:
    def __init__(
        self,
        db: Session,
        repo: ReconciliationRepository,
        account_service: AccountService,
    ) -> None:
        self.db = db
        self.repo = repo
        self.account_service = account_service

    @staticmethod
    def to_read(
        reconciliation: Reconciliation,
        *,
        account_name: str | None = None,
    ) -> ReconciliationRead:
        return ReconciliationRead(
            id=reconciliation.id,
            account_id=reconciliation.account_id,
            account_name=(
                account_name if account_name is not None else reconciliation.account.name
            ),
            reconciliation_date=reconciliation.reconciliation_date,
            calculated_balance=reconciliation.calculated_balance,
            actual_balance=reconciliation.actual_balance,
            difference=reconciliation.difference,
            status=ReconciliationStatus(reconciliation.status),
            note=reconciliation.note,
            created_at=reconciliation.created_at,
        )

    @staticmethod
    def _validate_date_range(filters: ReconciliationFilter) -> None:
        if (
            filters.date_from is not None
            and filters.date_to is not None
            and filters.date_to < filters.date_from
        ):
            raise BusinessRuleError(
                code="INVALID_DATE_RANGE",
                message="Дата окончания периода не может быть раньше даты начала.",
                details=[
                    ErrorDetailItem(
                        field="date_to",
                        message="Укажите дату окончания не раньше даты начала.",
                    )
                ],
            )

    def create_reconciliation(self, data: ReconciliationCreate) -> ReconciliationRead:
        account = self.account_service.ensure_account_is_active(data.account_id)
        account_name = account.name

        actual_balance = quantize_money(data.actual_balance)
        if abs(actual_balance) > MAX_AMOUNT:
            raise BusinessRuleError(
                code="AMOUNT_TOO_LARGE",
                message=(
                    f"Фактический остаток выходит за допустимые пределы (±{MAX_AMOUNT} ₽)."
                ),
                details=[
                    ErrorDetailItem(
                        field="actual_balance",
                        message=f"Значение должно находиться в пределах ±{MAX_AMOUNT} ₽.",
                    )
                ],
            )

        calculated_balance = quantize_money(
            self.account_service.get_balance(
                account.id,
                as_of_date=data.reconciliation_date,
            ).balance
        )
        difference = quantize_money(actual_balance - calculated_balance)
        if abs(difference) > MAX_AMOUNT:
            raise BusinessRuleError(
                code="DIFFERENCE_OUT_OF_RANGE",
                message=(
                    f"Разница сверки выходит за допустимые пределы (±{MAX_AMOUNT} ₽)."
                ),
                details=[
                    ErrorDetailItem(
                        field="actual_balance",
                        message="Проверьте корректность фактического остатка.",
                    )
                ],
            )

        status = (
            ReconciliationStatus.MATCHED
            if difference == ZERO_MONEY
            else ReconciliationStatus.DISCREPANCY
        )

        reconciliation = Reconciliation(
            account_id=account.id,
            reconciliation_date=data.reconciliation_date,
            calculated_balance=calculated_balance,
            actual_balance=actual_balance,
            difference=difference,
            status=status.value,
            note=data.note,
        )

        try:
            self.repo.add(reconciliation)
            self.db.commit()
            self.db.refresh(reconciliation)
        except Exception:
            self.db.rollback()
            raise

        return self.to_read(reconciliation, account_name=account_name)

    def list_reconciliations(
        self,
        filters: ReconciliationFilter | None = None,
    ) -> ReconciliationListResponse:
        effective_filters = filters or ReconciliationFilter()
        self._validate_date_range(effective_filters)

        items, total = self.repo.list_reconciliations(effective_filters)
        return ReconciliationListResponse(
            total=total,
            offset=effective_filters.offset,
            limit=effective_filters.limit,
            reconciliations=[self.to_read(item) for item in items],
        )

    def list_account_reconciliations(
        self,
        account_id: int,
        filters: ReconciliationFilter | None = None,
    ) -> ReconciliationListResponse:
        self.account_service.get_account(account_id)
        base_filters = filters or ReconciliationFilter()
        scoped_filters = base_filters.model_copy(update={"account_id": account_id})
        return self.list_reconciliations(scoped_filters)
