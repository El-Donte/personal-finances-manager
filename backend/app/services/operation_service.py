from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Protocol

from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import CategoryType, OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem, NotFoundError
from app.models import FinancialOperation
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.operation import (
    DuplicateWarning,
    OperationCreate,
    OperationCreateResponse,
    OperationFilter,
    OperationListResponse,
    OperationRead,
    OperationUpdate,
)
from app.services.account_service import AccountService
from app.services.category_service import CategoryService
from app.services.expression_parser import MAX_AMOUNT, evaluate_expression

_MANUAL_OPERATION_TYPES = frozenset({OperationType.INCOME, OperationType.EXPENSE})


class BudgetRecalculator(Protocol):
    def recalculate_for_operation(self, category_id: int, operation_date: date) -> None: ...


class OperationService:
    def __init__(
        self,
        db: Session,
        repo: OperationRepository,
        account_service: AccountService,
        category_service: CategoryService,
        budget_service: BudgetRecalculator | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.account_service = account_service
        self.category_service = category_service
        self.budget_service = budget_service

    @staticmethod
    def _to_read(operation: FinancialOperation) -> OperationRead:
        return OperationRead(
            id=operation.id,
            account_id=operation.account_id,
            account_name=operation.account.name,
            transfer_id=operation.transfer_id,
            category_id=operation.category_id,
            category_name=operation.category.name if operation.category is not None else None,
            operation_type=OperationType(operation.operation_type),
            amount=operation.amount,
            operation_date=operation.operation_date,
            comment=operation.comment,
            created_at=operation.created_at,
        )

    def _get_existing_operation(self, operation_id: int) -> FinancialOperation:
        operation = self.repo.get_by_id(operation_id)
        if operation is None:
            raise NotFoundError(
                code="OPERATION_NOT_FOUND",
                message=f"Операция с идентификатором {operation_id} не найдена.",
            )
        return operation

    @staticmethod
    def _resolve_manual_operation_type(raw_type: str) -> OperationType:
        try:
            op_type = OperationType(raw_type)
        except ValueError as exc:
            raise BusinessRuleError(
                code="OPERATION_TYPE_NOT_ALLOWED",
                message="Через операции можно создавать только доходы и расходы.",
                details=[
                    ErrorDetailItem(
                        field="operation_type",
                        message="Допустимые типы: income или expense.",
                    )
                ],
            ) from exc

        if op_type not in _MANUAL_OPERATION_TYPES:
            raise BusinessRuleError(
                code="OPERATION_TYPE_NOT_ALLOWED",
                message="Через операции можно создавать только доходы и расходы.",
                details=[
                    ErrorDetailItem(
                        field="operation_type",
                        message="Допустимые типы: income или expense.",
                    )
                ],
            )
        return op_type

    @staticmethod
    def _ensure_manual_operation(
        operation: FinancialOperation,
        code: str,
        action_label: str,
    ) -> None:
        if operation.operation_type not in (
            OperationType.INCOME.value,
            OperationType.EXPENSE.value,
        ):
            raise BusinessRuleError(
                code=code,
                message=(
                    f"{action_label} через журнал можно только операции дохода и расхода. "
                    "Начальный остаток и переводы управляются в соответствующих разделах."
                ),
            )

    @staticmethod
    def _amount_error(code: str, message: str) -> BusinessRuleError:
        return BusinessRuleError(
            code=code,
            message=message,
            details=[ErrorDetailItem(field="amount", message=message)],
        )

    @classmethod
    def _resolve_amount(cls, amount: Decimal | str | int) -> Decimal:
        if isinstance(amount, bool):
            raise cls._amount_error(
                "INVALID_AMOUNT_EXPRESSION",
                "Сумма должна быть числом или арифметическим выражением.",
            )

        if isinstance(amount, str):
            return evaluate_expression(amount, allow_zero=False, field="amount")

        if isinstance(amount, int):
            amount = Decimal(amount)

        if not isinstance(amount, Decimal):
            raise cls._amount_error(
                "INVALID_AMOUNT_EXPRESSION",
                "Сумма должна быть числом или арифметическим выражением.",
            )

        if not amount.is_finite():
            raise cls._amount_error(
                "INVALID_AMOUNT_EXPRESSION",
                "Сумма операции выходит за допустимые пределы.",
            )

        if amount <= ZERO_MONEY:
            raise cls._amount_error(
                "AMOUNT_MUST_BE_POSITIVE",
                "Сумма операции должна быть больше нуля.",
            )

        if amount > MAX_AMOUNT:
            raise cls._amount_error(
                "AMOUNT_TOO_LARGE",
                f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
            )

        try:
            result = quantize_money(amount)
        except InvalidOperation as exc:
            raise cls._amount_error(
                "AMOUNT_TOO_LARGE",
                f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
            ) from exc

        if result <= ZERO_MONEY:
            raise cls._amount_error(
                "AMOUNT_MUST_BE_POSITIVE",
                "Сумма операции должна быть больше нуля.",
            )

        if result > MAX_AMOUNT:
            raise cls._amount_error(
                "AMOUNT_TOO_LARGE",
                f"Сумма превышает максимально допустимое значение ({MAX_AMOUNT} ₽).",
            )

        return result

    def _recalculate_budget_targets(self, targets: list[tuple[int, date]]) -> None:
        if self.budget_service is None:
            return
        seen: set[tuple[int, date]] = set()
        for category_id, operation_date in targets:
            key = (category_id, operation_date)
            if key not in seen:
                seen.add(key)
                self.budget_service.recalculate_for_operation(
                    category_id=category_id,
                    operation_date=operation_date,
                )

    def list_operations(self, filters: OperationFilter | None = None) -> OperationListResponse:
        effective_filters = filters or OperationFilter()
        if (
            effective_filters.date_from is not None
            and effective_filters.date_to is not None
            and effective_filters.date_to < effective_filters.date_from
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

        items, total = self.repo.list_operations(effective_filters)
        return OperationListResponse(
            total=total,
            offset=effective_filters.offset,
            limit=effective_filters.limit,
            operations=[self._to_read(item) for item in items],
        )

    def get_operation(self, operation_id: int) -> OperationRead:
        operation = self._get_existing_operation(operation_id)
        return self._to_read(operation)

    def create_operation(self, data: OperationCreate) -> OperationCreateResponse:
        op_type = self._resolve_manual_operation_type(data.operation_type)
        resolved_amount = self._resolve_amount(data.amount)
        account = self.account_service.ensure_account_is_active(data.account_id)
        category = self.category_service.ensure_usable_category(
            data.category_id,
            CategoryType(op_type.value),
        )

        duplicate_ids = self.repo.find_potential_duplicate_ids(
            account_id=account.id,
            amount=resolved_amount,
            operation_type=op_type.value,
            operation_date=data.operation_date,
        )

        operation = FinancialOperation(
            account_id=account.id,
            category_id=category.id,
            operation_type=op_type.value,
            amount=resolved_amount,
            operation_date=data.operation_date,
            comment=data.comment,
        )

        try:
            self.repo.add(operation)
            self.db.flush()

            if op_type == OperationType.EXPENSE:
                self._recalculate_budget_targets([(category.id, data.operation_date)])

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire(operation)
        created = self._get_existing_operation(operation.id)

        duplicate_warning = None
        if duplicate_ids:
            duplicate_warning = DuplicateWarning(
                message=(
                    "Обнаружена похожая операция с тем же счётом, типом, суммой и датой. "
                    "Операция сохранена."
                ),
                matching_operation_ids=duplicate_ids,
            )

        return OperationCreateResponse(
            operation=self._to_read(created),
            duplicate_warning=duplicate_warning,
        )

    def update_operation(self, operation_id: int, data: OperationUpdate) -> OperationRead:
        operation = self._get_existing_operation(operation_id)
        self._ensure_manual_operation(
            operation,
            code="OPERATION_NOT_EDITABLE",
            action_label="Редактировать",
        )

        for field_name in ("amount", "operation_date", "category_id", "account_id"):
            if field_name in data.model_fields_set and getattr(data, field_name) is None:
                raise BusinessRuleError(
                    code="VALIDATION_ERROR",
                    message=f"Поле «{field_name}» не может быть пустым.",
                    details=[
                        ErrorDetailItem(
                            field=field_name,
                            message="Значение не может быть пустым.",
                        )
                    ],
                )

        old_amount = operation.amount
        old_category_id = operation.category_id
        old_date = operation.operation_date

        resolved_amount = (
            self._resolve_amount(data.amount) if data.amount is not None else None
        )

        if data.account_id is not None and data.account_id != operation.account_id:
            self.account_service.ensure_account_is_active(data.account_id)

        if data.category_id is not None and data.category_id != operation.category_id:
            self.category_service.ensure_usable_category(
                data.category_id,
                CategoryType(operation.operation_type),
            )

        if resolved_amount is not None:
            operation.amount = resolved_amount
        if data.operation_date is not None:
            operation.operation_date = data.operation_date
        if data.account_id is not None:
            operation.account_id = data.account_id
        if data.category_id is not None:
            operation.category_id = data.category_id
        if "comment" in data.model_fields_set:
            operation.comment = data.comment

        try:
            self.db.flush()

            budget_affected = (
                operation.operation_type == OperationType.EXPENSE.value
                and (
                    operation.amount != old_amount
                    or operation.category_id != old_category_id
                    or operation.operation_date != old_date
                )
            )
            if budget_affected:
                targets: list[tuple[int, date]] = []
                if old_category_id is not None:
                    targets.append((old_category_id, old_date))
                if operation.category_id is not None:
                    targets.append((operation.category_id, operation.operation_date))
                self._recalculate_budget_targets(targets)

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire(operation)
        updated = self._get_existing_operation(operation.id)
        return self._to_read(updated)

    def delete_operation(self, operation_id: int) -> None:
        operation = self._get_existing_operation(operation_id)
        self._ensure_manual_operation(
            operation,
            code="OPERATION_NOT_DELETABLE",
            action_label="Удалять",
        )

        op_type = operation.operation_type
        category_id = operation.category_id
        operation_date = operation.operation_date

        try:
            self.repo.delete(operation)
            self.db.flush()

            if op_type == OperationType.EXPENSE.value and category_id is not None:
                self._recalculate_budget_targets([(category_id, operation_date)])

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
