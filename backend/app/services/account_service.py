from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.decimal_utils import ZERO_MONEY, quantize_money
from app.core.enums import AccountType, OperationType
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models import Account, FinancialOperation
from app.repositories.account_repo import AccountRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import (
    AccountBalanceRead,
    AccountCreate,
    AccountRead,
    AccountUpdate,
)


class AccountService:
    def __init__(
        self,
        db: Session,
        repo: AccountRepository,
        operation_repo: OperationRepository,
    ) -> None:
        self.db = db
        self.repo = repo
        self.operation_repo = operation_repo

    @staticmethod
    def _to_read(account: Account, balance: Decimal, as_of_date: date) -> AccountRead:
        return AccountRead(
            id=account.id,
            name=account.name,
            account_type=AccountType(account.account_type),
            currency=account.currency,
            is_archived=account.is_archived,
            balance=balance,
            balance_as_of=as_of_date,
            created_at=account.created_at,
            updated_at=account.updated_at,
        )

    def _get_existing_account(self, account_id: int) -> Account:
        account = self.repo.get_by_id(account_id)
        if account is None:
            raise NotFoundError(
                code="ACCOUNT_NOT_FOUND",
                message=f"Счёт с идентификатором {account_id} не найден.",
            )
        return account

    def _commit_and_refresh(self, account: Account) -> Account:
        try:
            self.db.commit()
            self.db.refresh(account)
        except Exception:
            self.db.rollback()
            raise
        return account

    @staticmethod
    def _ensure_not_archived(account: Account, message: str) -> Account:
        if account.is_archived:
            raise BusinessRuleError(
                code="ACCOUNT_ARCHIVED",
                message=message,
            )
        return account

    def ensure_account_is_active(self, account_id: int) -> Account:
        account = self._get_existing_account(account_id)
        return self._ensure_not_archived(
            account,
            f"Счёт «{account.name}» находится в архиве и недоступен для новых операций.",
        )

    def list_accounts(
        self,
        is_archived: bool | None = None,
        as_of_date: date | None = None,
    ) -> list[AccountRead]:
        target_date = as_of_date or date.today()
        accounts = self.repo.list_accounts(is_archived=is_archived)
        balances = self.repo.get_balances_map([acc.id for acc in accounts], target_date)

        return [
            self._to_read(acc, balances.get(acc.id, ZERO_MONEY), target_date)
            for acc in accounts
        ]

    def get_account(
        self,
        account_id: int,
        as_of_date: date | None = None,
    ) -> AccountRead:
        target_date = as_of_date or date.today()
        acc = self._get_existing_account(account_id)
        balance = self.repo.get_balance(acc.id, target_date)
        return self._to_read(acc, balance, target_date)

    def get_balance(
        self,
        account_id: int,
        as_of_date: date | None = None,
    ) -> AccountBalanceRead:
        target_date = as_of_date or date.today()
        acc = self._get_existing_account(account_id)
        balance = self.repo.get_balance(acc.id, target_date)

        return AccountBalanceRead(
            account_id=acc.id,
            balance=balance,
            currency=acc.currency,
            as_of_date=target_date,
        )

    def create_account(self, data: AccountCreate) -> AccountRead:
        today = date.today()
        account = Account(
            name=data.name,
            account_type=data.account_type.value,
            currency="RUB",
            is_archived=False,
        )
        try:
            self.repo.add(account)
            self.db.flush()

            if data.opening_balance is not None:
                opening_op = FinancialOperation(
                    account_id=account.id,
                    amount=quantize_money(data.opening_balance),
                    operation_type=OperationType.OPENING_BALANCE.value,
                    operation_date=data.opening_balance_date or today,
                    comment="Начальный остаток",
                )
                self.operation_repo.add(opening_op)

            self.db.commit()
            self.db.refresh(account)
        except Exception:
            self.db.rollback()
            raise

        balance = self.repo.get_balance(account.id, today)
        return self._to_read(account, balance, today)

    def update_account(self, account_id: int, data: AccountUpdate) -> AccountRead:
        account = self._get_existing_account(account_id)
        self._ensure_not_archived(
            account,
            f"Счёт «{account.name}» находится в архиве и недоступен для редактирования.",
        )

        if data.name is not None:
            account.name = data.name
        if data.account_type is not None:
            account.account_type = data.account_type.value

        account = self._commit_and_refresh(account)
        today = date.today()
        balance = self.repo.get_balance(account.id, today)
        return self._to_read(account, balance, today)

    def archive_account(self, account_id: int) -> AccountRead:
        account = self._get_existing_account(account_id)
        if not account.is_archived:
            account.is_archived = True
            account = self._commit_and_refresh(account)

        today = date.today()
        balance = self.repo.get_balance(account.id, today)
        return self._to_read(account, balance, today)
