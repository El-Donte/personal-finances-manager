from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType, OperationType
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.db.session import get_db
from app.main import app
from app.models import FinancialOperation
from app.repositories.account_repo import AccountRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.account import AccountCreate, AccountUpdate
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.operation import OperationCreate
from app.schemas.dto.transfer import TransferCreate
from app.services.account_service import AccountService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService
from app.services.operation_service import OperationService
from app.services.transfer_service import TransferService


class _Env:
    def __init__(self, db: Session) -> None:
        account_repo = AccountRepository(db)
        category_repo = CategoryRepository(db)
        operation_repo = OperationRepository(db)
        transfer_repo = TransferRepository(db)
        budget_repo = BudgetRepository(db)

        self.account_service = AccountService(
            db=db, repo=account_repo, operation_repo=operation_repo
        )
        self.category_service = CategoryService(db=db, repo=category_repo)
        self.budget_service = BudgetService(
            db=db, repo=budget_repo, category_service=self.category_service
        )
        self.operation_service = OperationService(
            db=db,
            repo=operation_repo,
            account_service=self.account_service,
            category_service=self.category_service,
            budget_service=self.budget_service,
        )
        self.transfer_service = TransferService(
            db=db,
            repo=transfer_repo,
            operation_repo=operation_repo,
            account_service=self.account_service,
        )


@pytest.fixture()
def client(db_session: Session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_at01_create_account_with_opening_balance_creates_operation(
    db_session: Session,
) -> None:
    env = _Env(db_session)

    account = env.account_service.create_account(
        AccountCreate(
            name="Основная карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )

    assert account.currency == "RUB"
    assert account.is_archived is False
    assert account.balance == Decimal("10000.00")

    ops = list(
        db_session.scalars(
            select(FinancialOperation).where(FinancialOperation.account_id == account.id)
        ).all()
    )
    assert len(ops) == 1
    assert ops[0].operation_type == OperationType.OPENING_BALANCE.value
    assert ops[0].amount == Decimal("10000.00")
    assert ops[0].operation_date == date(2026, 12, 1)
    assert ops[0].category_id is None
    assert ops[0].transfer_id is None

    # Before opening balance date, balance must be 0.00
    assert env.account_service.get_balance(
        account.id, as_of_date=date(2026, 11, 30)
    ).balance == Decimal("0.00")


def test_account_balance_formula_on_selected_dates(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    savings = env.account_service.create_account(
        AccountCreate(
            name="Накопительный",
            account_type=AccountType.SAVINGS,
        )
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )

    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("5000.00"),
            operation_date=date(2026, 12, 2),
            account_id=card.id,
            category_id=salary.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("1200.50"),
            operation_date=date(2026, 12, 3),
            account_id=card.id,
            category_id=food.id,
        )
    )
    env.transfer_service.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=savings.id,
            amount=Decimal("3000.00"),
            operation_date=date(2026, 12, 4),
        )
    )
    env.transfer_service.create_transfer(
        TransferCreate(
            source_account_id=savings.id,
            target_account_id=card.id,
            amount=Decimal("500.00"),
            operation_date=date(2026, 12, 5),
        )
    )

    # opening(10000) + income(5000) - expense(1200.50) - out(3000) + in(500) = 11299.50
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 1)
    ).balance == Decimal("10000.00")
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 2)
    ).balance == Decimal("15000.00")
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 3)
    ).balance == Decimal("13799.50")
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 4)
    ).balance == Decimal("10799.50")
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 5)
    ).balance == Decimal("11299.50")
    assert env.account_service.get_balance(
        savings.id, as_of_date=date(2026, 12, 5)
    ).balance == Decimal("2500.00")


def test_update_account_keeps_history_and_archive_blocks_new_operations_at15(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Старое имя",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("4000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    created_op = env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("500.00"),
            operation_date=date(2026, 12, 2),
            account_id=card.id,
            category_id=food.id,
        )
    )

    updated = env.account_service.update_account(
        card.id,
        AccountUpdate(name="Новое имя", account_type=AccountType.CASH),
    )
    assert updated.name == "Новое имя"
    assert updated.account_type == AccountType.CASH
    assert updated.balance == Decimal("3500.00")
    assert env.operation_service.get_operation(created_op.operation.id).account_name == (
        "Новое имя"
    )

    archived = env.account_service.archive_account(card.id)
    assert archived.is_archived is True
    assert archived.balance == Decimal("3500.00")

    active_list = env.account_service.list_accounts(is_archived=False)
    archived_list = env.account_service.list_accounts(is_archived=True)
    assert active_list == []
    assert [acc.id for acc in archived_list] == [card.id]

    with pytest.raises(BusinessRuleError) as edit_exc:
        env.account_service.update_account(card.id, AccountUpdate(name="Нельзя"))
    assert edit_exc.value.code == "ACCOUNT_ARCHIVED"

    with pytest.raises(BusinessRuleError) as op_exc:
        env.operation_service.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 12, 3),
                account_id=card.id,
                category_id=food.id,
            )
        )
    assert op_exc.value.code == "ACCOUNT_ARCHIVED"

    # Historical operation still readable
    assert env.operation_service.get_operation(created_op.operation.id).amount == Decimal(
        "500.00"
    )


def test_account_not_found_raises(db_session: Session) -> None:
    env = _Env(db_session)
    with pytest.raises(NotFoundError) as exc_info:
        env.account_service.get_account(999999)
    assert exc_info.value.code == "ACCOUNT_NOT_FOUND"


def test_accounts_api_crud_archive_and_balance(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/accounts",
        json={
            "name": "Наличные",
            "account_type": "cash",
            "opening_balance": "10000.00",
            "opening_balance_date": "2026-12-01",
        },
    )
    assert create_resp.status_code == 201
    acc_id = create_resp.json()["id"]
    assert create_resp.json()["balance"] == "10000.00"

    patch_resp = client.patch(
        f"/api/v1/accounts/{acc_id}",
        json={"name": "Кошелёк"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Кошелёк"

    bal_resp = client.get(
        f"/api/v1/accounts/{acc_id}/balance",
        params={"as_of_date": "2026-12-01"},
    )
    assert bal_resp.status_code == 200
    assert bal_resp.json()["balance"] == "10000.00"

    archive_resp = client.post(f"/api/v1/accounts/{acc_id}/archive")
    assert archive_resp.status_code == 200
    assert archive_resp.json()["is_archived"] is True

    assert client.get("/api/v1/accounts", params={"is_archived": False}).json() == []
    assert len(client.get("/api/v1/accounts", params={"is_archived": True}).json()) == 1
    assert client.get("/api/v1/accounts/999999").status_code == 404
