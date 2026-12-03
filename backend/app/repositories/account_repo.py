from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import OperationType
from app.models import Account, FinancialOperation


class AccountRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, account_id: int) -> Account | None:
        return self.db.get(Account, account_id)

    def list_accounts(self, is_archived: bool | None) -> list[Account]:
        stmt = select(Account)
        if is_archived is not None:
            stmt = stmt.where(Account.is_archived.is_(is_archived))
        stmt = stmt.order_by(Account.is_archived.asc(), Account.created_at.asc(), Account.id.asc())
        return list(self.db.scalars(stmt).all())

    def add(self, account: Account) -> Account:
        self.db.add(account)
        return account

    def get_balances_map(
        self,
        account_ids: list[int],
        as_of_date: date,
    ) -> dict[int, Decimal]:
        if not account_ids:
            return {}

        signed_amount = case(
            (
                FinancialOperation.operation_type.in_(
                    [
                        OperationType.OPENING_BALANCE.value,
                        OperationType.INCOME.value,
                        OperationType.TRANSFER_IN.value,
                    ]
                ),
                FinancialOperation.amount,
            ),
            (
                FinancialOperation.operation_type.in_(
                    [
                        OperationType.EXPENSE.value,
                        OperationType.TRANSFER_OUT.value,
                    ]
                ),
                -FinancialOperation.amount,
            ),
            else_=ZERO_MONEY,
        )

        stmt = (
            select(
                FinancialOperation.account_id,
                func.coalesce(func.sum(signed_amount), ZERO_MONEY).label("balance"),
            )
            .where(
                FinancialOperation.account_id.in_(account_ids),
                FinancialOperation.operation_date <= as_of_date,
            )
            .group_by(FinancialOperation.account_id)
        )

        rows = self.db.execute(stmt).all()
        result = {acc_id: ZERO_MONEY for acc_id in account_ids}

        for acc_id, balance in rows:
            decimal_balance = (
                balance if isinstance(balance, Decimal) else Decimal(str(balance))
            )
            result[acc_id] = quantize_money(decimal_balance)

        return result

    def get_balance(self, account_id: int, as_of_date: date) -> Decimal:
        return self.get_balances_map([account_id], as_of_date).get(account_id, ZERO_MONEY)
