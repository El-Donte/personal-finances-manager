from sqlalchemy.orm import Session

from app.models import FinancialOperation


class OperationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, operation: FinancialOperation) -> FinancialOperation:
        self.db.add(operation)
        return operation
