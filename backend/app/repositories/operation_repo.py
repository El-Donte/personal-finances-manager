from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import FinancialOperation
from app.schemas.dto.operation import OperationFilter


class OperationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, operation: FinancialOperation) -> FinancialOperation:
        self.db.add(operation)
        return operation

    def delete(self, operation: FinancialOperation) -> None:
        self.db.delete(operation)

    def get_by_id(self, operation_id: int) -> FinancialOperation | None:
        stmt = (
            select(FinancialOperation)
            .options(
                joinedload(FinancialOperation.account),
                joinedload(FinancialOperation.category),
            )
            .where(FinancialOperation.id == operation_id)
        )

        return self.db.scalar(stmt)

    def list_operations(
        self,
        filters: OperationFilter,
    ) -> tuple[list[FinancialOperation], int]:
        conditions = []
        if filters.account_id is not None:
            conditions.append(FinancialOperation.account_id == filters.account_id)
        if filters.category_id is not None:
            conditions.append(FinancialOperation.category_id == filters.category_id)
        if filters.date_from is not None:
            conditions.append(FinancialOperation.operation_date >= filters.date_from)
        if filters.date_to is not None:
            conditions.append(FinancialOperation.operation_date <= filters.date_to)
        if filters.operation_type is not None:
            conditions.append(FinancialOperation.operation_type == filters.operation_type.value)

        total = self.db.scalar(select(func.count(FinancialOperation.id)).where(*conditions)) or 0

        stmt = (
            select(FinancialOperation)
            .options(
                joinedload(FinancialOperation.account),
                joinedload(FinancialOperation.category),
            )
            .where(*conditions)
            .order_by(
                FinancialOperation.operation_date.desc(),
                FinancialOperation.created_at.desc(),
                FinancialOperation.id.desc(),
            )
            .limit(filters.limit)
            .offset(filters.offset)
        )

        items = list(self.db.scalars(stmt).all())
        return items, total

    def find_potential_duplicate_ids(
        self,
        account_id: int,
        amount: Decimal,
        operation_type: str,
        operation_date: date,
        exclude_id: int | None = None,
    ) -> list[int]:
        stmt = select(FinancialOperation.id).where(
            FinancialOperation.account_id == account_id,
            FinancialOperation.operation_type == operation_type,
            FinancialOperation.amount == amount,
            FinancialOperation.operation_date == operation_date,
        )

        if exclude_id is not None:
            stmt = stmt.where(FinancialOperation.id != exclude_id)

        stmt = stmt.order_by(FinancialOperation.id.desc())
        return list(self.db.scalars(stmt).all())