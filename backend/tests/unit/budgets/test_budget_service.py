from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType, PeriodType
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.db.session import get_db
from app.main import app
from app.repositories.account_repo import AccountRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPlanUpsert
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


def test_at08_plan_fact_tracks_limit_exceeded_and_excludes_transfers(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("20000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    cash = env.account_service.create_account(
        AccountCreate(name="Наличные", account_type=AccountType.CASH)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )

    period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    env.budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=food.id, planned_amount=Decimal("5000.00")),
    )

    # Income and transfer must NOT affect budget facts
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("50000.00"),
            operation_date=date(2026, 12, 2),
            account_id=card.id,
            category_id=salary.id,
        )
    )
    env.transfer_service.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("3000.00"),
            operation_date=date(2026, 12, 3),
        )
    )
    # Two expenses totalling 5500.00
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("3000.00"),
            operation_date=date(2026, 12, 4),
            account_id=card.id,
            category_id=food.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("2500.00"),
            operation_date=date(2026, 12, 10),
            account_id=cash.id,
            category_id=food.id,
        )
    )

    report = env.budget_service.get_plan_fact(period.id)
    assert report.total_planned == Decimal("5000.00")
    assert report.total_actual == Decimal("5500.00")
    assert report.total_exceeded == Decimal("500.00")
    assert len(report.items) == 1
    item = report.items[0]
    assert item.is_planned is True
    assert item.planned_amount == Decimal("5000.00")
    assert item.actual_amount == Decimal("5500.00")
    assert item.variance_amount == Decimal("-500.00")
    assert item.exceeded_amount == Decimal("500.00")
    assert item.is_exceeded is True
    assert item.execution_percent == Decimal("110.00")


def test_at09_duplicate_budget_period_rejected(db_session: Session) -> None:
    env = _Env(db_session)
    payload = BudgetPeriodCreate(
        period_type=PeriodType.MONTH,
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 31),
    )
    env.budget_service.create_period(payload)

    with pytest.raises(ConflictError) as exc_info:
        env.budget_service.create_period(payload)
    assert exc_info.value.code == "PERIOD_ALREADY_EXISTS"

    # Different period_type with same dates is allowed
    week_like = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.WEEK,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    assert week_like.period_type == PeriodType.WEEK


def test_budget_rejects_income_category_and_caps_execution_percent(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        env.budget_service.upsert_plan(
            period.id,
            BudgetPlanUpsert(category_id=salary.id, planned_amount=Decimal("1000.00")),
        )
    assert exc_info.value.code == "CATEGORY_TYPE_MISMATCH"

    # Huge overspend caps execution_percent at 9999.99 (NUMERIC(6, 2))
    env.budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=food.id, planned_amount=Decimal("1.00")),
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("500.00"),
            operation_date=date(2026, 12, 5),
            account_id=card.id,
            category_id=food.id,
        )
    )
    report = env.budget_service.get_plan_fact(period.id)
    assert report.items[0].execution_percent == Decimal("9999.99")


def test_budget_initializes_unplanned_facts_and_delete_plan_behavior(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    unused = env.category_service.create_category(
        CategoryCreate(name="Подарки", category_type=CategoryType.EXPENSE)
    )

    # Create expense BEFORE creating budget period
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("1500.00"),
            operation_date=date(2026, 12, 5),
            account_id=card.id,
            category_id=food.id,
        )
    )

    period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    initial_report = env.budget_service.get_plan_fact(period.id)
    assert len(initial_report.items) == 1
    assert initial_report.items[0].is_planned is False
    assert initial_report.items[0].plan_id is None
    assert initial_report.items[0].planned_amount is None
    assert initial_report.items[0].variance_amount is None
    assert initial_report.items[0].execution_percent is None
    assert initial_report.items[0].actual_amount == Decimal("1500.00")

    # Assign plans then delete both
    env.budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=food.id, planned_amount=Decimal("2000.00")),
    )
    env.budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=unused.id, planned_amount=Decimal("1000.00")),
    )
    env.budget_service.delete_plan(period.id, food.id)
    env.budget_service.delete_plan(period.id, unused.id)

    after_delete = env.budget_service.get_plan_fact(period.id)
    # "Подарки" had 0 actual -> removed; "Еда" kept as unplanned with 1500.00
    assert len(after_delete.items) == 1
    assert after_delete.items[0].category_id == food.id
    assert after_delete.items[0].is_planned is False
    assert after_delete.items[0].actual_amount == Decimal("1500.00")

    with pytest.raises(NotFoundError) as nf_exc:
        env.budget_service.delete_plan(period.id, unused.id)
    assert nf_exc.value.code == "BUDGET_PLAN_NOT_FOUND"


def test_budgets_api_flow(client: TestClient, db_session: Session) -> None:
    cat_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    food = cat_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )

    period_resp = client.post(
        "/api/v1/budgets/periods",
        json={
            "period_type": "month",
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
        },
    )
    assert period_resp.status_code == 201
    period_id = period_resp.json()["id"]

    # Duplicate period -> 409
    dup_resp = client.post(
        "/api/v1/budgets/periods",
        json={
            "period_type": "month",
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
        },
    )
    assert dup_resp.status_code == 409

    put_resp = client.put(
        f"/api/v1/budgets/periods/{period_id}/plans",
        json={"category_id": food.id, "planned_amount": "5000.00"},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["planned_amount"] == "5000.00"

    assert len(client.get(f"/api/v1/budgets/periods/{period_id}/plans").json()) == 1

    pf_resp = client.get(f"/api/v1/budgets/periods/{period_id}/plan-fact")
    assert pf_resp.status_code == 200
    assert pf_resp.json()["total_planned"] == "5000.00"

    del_resp = client.delete(
        f"/api/v1/budgets/periods/{period_id}/plans",
        params={"category_id": food.id},
    )
    assert del_resp.status_code == 204
    assert client.get("/api/v1/budgets/periods/999999/plan-fact").status_code == 404
