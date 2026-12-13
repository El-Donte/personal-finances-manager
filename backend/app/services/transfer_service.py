from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.enums import OperationType
from app.core.exceptions import BusinessRuleError, ErrorDetailItem, NotFoundError
from app.core.utils import normalize_comment, resolve_amount
from app.models import FinancialOperation, Transfer
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.transfer import TransferCreate, TransferRead, TransferUpdate
from app.services.account_service import AccountService
from app.services.operation_service import OperationService


class TransferService:
    def __init__(
        self,
        db: Session,
        repo: TransferRepository,
        operation_repo: OperationRepository,
        account_service: AccountService,
    ) -> None:
        self.db = db
        self.repo = repo
        self.operation_repo = operation_repo
        self.account_service = account_service

    @staticmethod
    def _extract_operations(
        transfer: Transfer,
    ) -> tuple[FinancialOperation, FinancialOperation]:
        out_op = next(
            (
                op
                for op in transfer.operations
                if op.operation_type == OperationType.TRANSFER_OUT.value
            ),
            None,
        )
        in_op = next(
            (
                op
                for op in transfer.operations
                if op.operation_type == OperationType.TRANSFER_IN.value
            ),
            None,
        )
        if out_op is None or in_op is None or len(transfer.operations) != 2:
            raise BusinessRuleError(
                code="INVALID_TRANSFER_STATE",
                message=f"Перевод {transfer.id} содержит некорректный набор операций.",
            )
        return out_op, in_op

    @classmethod
    def _to_read(cls, transfer: Transfer) -> TransferRead:
        out_op, in_op = cls._extract_operations(transfer)

        return TransferRead(
            id=transfer.id,
            source_account_id=out_op.account_id,
            target_account_id=in_op.account_id,
            source_account_name=out_op.account.name,
            target_account_name=in_op.account.name,
            amount=out_op.amount,
            comment=transfer.comment,
            operation_date=out_op.operation_date,
            operations=[
                OperationService.to_read(out_op),
                OperationService.to_read(in_op),
            ],
            created_at=transfer.created_at,
        )

    def _get_existing_transfer(self, transfer_id: int) -> Transfer:
        transfer = self.repo.get_by_id(transfer_id)
        if transfer is None:
            raise NotFoundError(
                code="TRANSFER_NOT_FOUND",
                message=f"Перевод с идентификатором {transfer_id} не найден.",
            )
        return transfer

    @staticmethod
    def _operation_comment(operation_type: OperationType, comment: str | None) -> str:
        is_out = operation_type == OperationType.TRANSFER_OUT
        return comment or ("Исходящий перевод" if is_out else "Входящий перевод")

    @staticmethod
    def _validate_distinct_accounts(
        source_account_id: int,
        target_account_id: int,
        *,
        error_field: str = "target_account_id",
    ) -> None:
        if source_account_id == target_account_id:
            raise BusinessRuleError(
                code="TRANSFER_SAME_ACCOUNT",
                message="Счёт-источник и счёт-получатель должны различаться.",
                details=[
                    ErrorDetailItem(
                        field=error_field,
                        message="Выберите счёт, отличный от счёта-источника.",
                    )
                ],
            )

    @classmethod
    def _create_operation(
        cls,
        operation_type: OperationType,
        data: TransferCreate,
        amount: Decimal,
        transfer_id: int,
    ) -> FinancialOperation:
        is_out = operation_type == OperationType.TRANSFER_OUT
        return FinancialOperation(
            account_id=data.source_account_id if is_out else data.target_account_id,
            amount=amount,
            operation_type=operation_type.value,
            operation_date=data.operation_date,
            transfer_id=transfer_id,
            category_id=None,
            comment=cls._operation_comment(operation_type, data.comment),
        )

    def get_transfer(self, transfer_id: int) -> TransferRead:
        transfer = self._get_existing_transfer(transfer_id)
        return self._to_read(transfer)

    def list_transfers(self) -> list[TransferRead]:
        transfers = self.repo.list_transfers()
        return [self._to_read(transfer) for transfer in transfers]

    def create_transfer(self, data: TransferCreate) -> TransferRead:
        self._validate_distinct_accounts(data.source_account_id, data.target_account_id)

        self.account_service.ensure_account_is_active(data.source_account_id)
        self.account_service.ensure_account_is_active(data.target_account_id)

        resolved_amount = resolve_amount(data.amount, allow_expression=False)

        transfer = Transfer(comment=data.comment)
        try:
            self.repo.add(transfer)
            self.db.flush()

            transfer_out_operation = self._create_operation(
                operation_type=OperationType.TRANSFER_OUT,
                data=data,
                amount=resolved_amount,
                transfer_id=transfer.id,
            )
            transfer_in_operation = self._create_operation(
                operation_type=OperationType.TRANSFER_IN,
                data=data,
                amount=resolved_amount,
                transfer_id=transfer.id,
            )

            self.operation_repo.add(transfer_out_operation)
            self.operation_repo.add(transfer_in_operation)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire(transfer)
        created = self._get_existing_transfer(transfer.id)
        return self._to_read(created)

    def update_transfer(self, transfer_id: int, data: TransferUpdate) -> TransferRead:
        transfer = self._get_existing_transfer(transfer_id)
        out_op, in_op = self._extract_operations(transfer)

        if not data.model_fields_set:
            raise BusinessRuleError(
                code="VALIDATION_ERROR",
                message="Необходимо передать хотя бы одно поле для обновления.",
            )

        for field_name in ("source_account_id", "target_account_id", "amount", "operation_date"):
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

        new_source_account_id = (
            data.source_account_id if data.source_account_id is not None else out_op.account_id
        )
        new_target_account_id = (
            data.target_account_id if data.target_account_id is not None else in_op.account_id
        )

        error_field = (
            "source_account_id"
            if "source_account_id" in data.model_fields_set
            and "target_account_id" not in data.model_fields_set
            else "target_account_id"
        )
        self._validate_distinct_accounts(
            new_source_account_id,
            new_target_account_id,
            error_field=error_field,
        )

        if new_source_account_id != out_op.account_id:
            self.account_service.ensure_account_is_active(new_source_account_id)
        if new_target_account_id != in_op.account_id:
            self.account_service.ensure_account_is_active(new_target_account_id)

        resolved_amount = (
            resolve_amount(data.amount, allow_expression=False)
            if data.amount is not None
            else None
        )

        out_op.account_id = new_source_account_id
        in_op.account_id = new_target_account_id

        if resolved_amount is not None:
            out_op.amount = resolved_amount
            in_op.amount = resolved_amount

        if data.operation_date is not None:
            out_op.operation_date = data.operation_date
            in_op.operation_date = data.operation_date

        if "comment" in data.model_fields_set:
            normalized_comment = normalize_comment(data.comment)
            transfer.comment = normalized_comment
            out_op.comment = self._operation_comment(
                OperationType.TRANSFER_OUT, normalized_comment
            )
            in_op.comment = self._operation_comment(
                OperationType.TRANSFER_IN, normalized_comment
            )

        try:
            self.db.flush()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire(transfer)
        self.db.expire(out_op)
        self.db.expire(in_op)
        updated = self._get_existing_transfer(transfer.id)
        return self._to_read(updated)

    def delete_transfer(self, transfer_id: int) -> None:
        transfer = self._get_existing_transfer(transfer_id)

        try:
            self.repo.delete(transfer)
            self.db.flush()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise