from collections.abc import Collection, Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import OperationType
from app.models import FinancialOperation
from app.models.import_data import ImportBatch, ImportRow
from app.schemas.dto.import_data import ImportPreviewFilter


class ImportRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_batch_by_id(self, batch_id: int) -> ImportBatch | None:
        return self.db.get(ImportBatch, batch_id)

    def get_rows_by_batch(self, batch_id: int) -> list[ImportRow]:
        stmt = (
            select(ImportRow)
            .where(ImportRow.import_batch_id == batch_id)
            .order_by(ImportRow.row_number.asc())
        )
        return list(self.db.scalars(stmt).all())

    def add_batch(self, batch: ImportBatch) -> ImportBatch:
        self.db.add(batch)
        return batch

    def add_rows(self, rows: Sequence[ImportRow]) -> None:
        self.db.add_all(rows)

    def get_operation_duplicate_keys(
        self,
        account_ids: Collection[int],
        date_from: date,
        date_to: date,
    ) -> list[tuple[int, str, Decimal, date]]:
        if not account_ids:
            return []

        stmt = select(
            FinancialOperation.account_id,
            FinancialOperation.operation_type,
            FinancialOperation.amount,
            FinancialOperation.operation_date,
        ).where(
            FinancialOperation.account_id.in_(account_ids),
            FinancialOperation.operation_date.between(date_from, date_to),
            FinancialOperation.operation_type.in_(
                (OperationType.EXPENSE.value, OperationType.INCOME.value)
            ),
        )

        rows = self.db.execute(stmt).all()
        return [(row[0], row[1], row[2], row[3]) for row in rows]

    def get_row_status_counts(self, batch_id: int) -> dict[str, int]:
        stmt = (
            select(ImportRow.row_status, func.count(ImportRow.id))
            .where(ImportRow.import_batch_id == batch_id)
            .group_by(ImportRow.row_status)
        )

        return {row[0]: int(row[1]) for row in self.db.execute(stmt).all()}

    def list_rows(self, batch_id: int, filters: ImportPreviewFilter) -> list[ImportRow]:
        conditions = [ImportRow.import_batch_id == batch_id]
        if filters.row_status is not None:
            conditions.append(ImportRow.row_status == filters.row_status.value)

        stmt = (
            select(ImportRow)
            .where(*conditions)
            .order_by(ImportRow.row_number.asc())
            .limit(filters.limit)
            .offset(filters.offset)
        )

        return list(self.db.scalars(stmt).all())

