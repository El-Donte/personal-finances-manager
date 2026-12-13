from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Transfer, FinancialOperation


class TransferRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, transfer: Transfer) -> Transfer:
        self.db.add(transfer)
        return transfer

    def delete(self, transfer: Transfer) -> None:
        self.db.delete(transfer)

    def get_by_id(self, transfer_id: int) -> Transfer | None:
        stmt = (
            select(Transfer)
            .options(
                selectinload(Transfer.operations).joinedload(FinancialOperation.account),
                selectinload(Transfer.operations).joinedload(FinancialOperation.category),
            )
            .where(Transfer.id == transfer_id)
        )

        return self.db.scalar(stmt)

    def list_transfers(self) -> list[Transfer]:
        stmt = (
            select(Transfer)
            .options(
                selectinload(Transfer.operations).joinedload(FinancialOperation.account),
                selectinload(Transfer.operations).joinedload(FinancialOperation.category),
            )
            .order_by(Transfer.created_at.desc(), Transfer.id.desc())
        )

        return list(self.db.scalars(stmt).all())