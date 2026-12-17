from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload

from app.models import Reconciliation
from app.schemas.dto.reconciliation import ReconciliationFilter


class ReconciliationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, recon: Reconciliation) -> Reconciliation:
        self.db.add(recon)
        return recon

    def list_reconciliations(self, filters: ReconciliationFilter) -> tuple[list[Reconciliation], int]:
        conditions = []
        if filters.account_id is not None:
            conditions.append(Reconciliation.account_id == filters.account_id)
        if filters.status is not None:
            conditions.append(Reconciliation.status == filters.status.value)
        if filters.date_from  is not None:
            conditions.append(Reconciliation.reconciliation_date >= filters.date_from)
        if filters.date_to is not None:
            conditions.append(Reconciliation.reconciliation_date <= filters.date_to)

        total = self.db.scalar(select(func.count(Reconciliation.id)).where(*conditions)) or 0

        stmt = (
            select(Reconciliation)
            .options(
                joinedload(Reconciliation.account)
            )
            .where(*conditions)
            .order_by(
                Reconciliation.reconciliation_date.desc(),
                Reconciliation.created_at.desc(),
                Reconciliation.id.desc(),
            )
            .limit(filters.limit)
            .offset(filters.offset)
        )

        recons = list(self.db.scalars(stmt).all())
        return recons, total
