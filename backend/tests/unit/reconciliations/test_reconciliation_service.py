from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import AccountType, ReconciliationStatus
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.db.session import get_db
from app.main import app
from app.models import FinancialOperation
from app.repositories.account_repo import AccountRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.reconciliation import ReconciliationCreate, ReconciliationFilter
from app.services.account_service import AccountService
from app.services.reconciliation_service import ReconciliationService


class _Env:
    def __init__(self, db: Session) -> None:
        account_repo = AccountRepository(db)
        operation_repo = OperationRepository(db)
        reconciliation_repo = ReconciliationRepository(db)

        self.account_service = AccountService(
            db=db, repo=account_repo, operation_repo=operation_repo
        )
        self.reconciliation_service = ReconciliationService(
            db=db, repo=reconciliation_repo, account_service=self.account_service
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


def test_at10_reconciliation_saves_discrepancy_without_autocorrection(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("8300.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )

    ops_before = db_session.scalar(select(func.count(FinancialOperation.id)))

    result = env.reconciliation_service.create_reconciliation(
        ReconciliationCreate(
            account_id=card.id,
            reconciliation_date=date(2026, 12, 10),
            actual_balance=Decimal("7600.00"),
            note="Не хватает 700 рублей",
        )
    )

    assert result.calculated_balance == Decimal("8300.00")
    assert result.actual_balance == Decimal("7600.00")
    assert result.difference == Decimal("-700.00")
    assert result.status == ReconciliationStatus.DISCREPANCY
    assert result.note == "Не хватает 700 рублей"

    # No auto-correction operation created; calculated balance unchanged
    ops_after = db_session.scalar(select(func.count(FinancialOperation.id)))
    assert ops_after == ops_before
    assert env.account_service.get_balance(
        card.id, as_of_date=date(2026, 12, 10)
    ).balance == Decimal("8300.00")


def test_reconciliation_matched_positive_diff_and_history_filters(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("5000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )

    matched = env.reconciliation_service.create_reconciliation(
        ReconciliationCreate(
            account_id=card.id,
            reconciliation_date=date(2026, 12, 2),
            actual_balance=Decimal("5000.00"),
        )
    )
    assert matched.status == ReconciliationStatus.MATCHED
    assert matched.difference == Decimal("0.00")

    positive = env.reconciliation_service.create_reconciliation(
        ReconciliationCreate(
            account_id=card.id,
            reconciliation_date=date(2026, 12, 5),
            actual_balance=Decimal("5300.00"),
        )
    )
    assert positive.status == ReconciliationStatus.DISCREPANCY
    assert positive.difference == Decimal("300.00")

    # Repeated reconciliation preserves both records (newest date first)
    all_items = env.reconciliation_service.list_account_reconciliations(card.id)
    assert all_items.total == 2
    assert [item.id for item in all_items.reconciliations] == [positive.id, matched.id]

    only_matched = env.reconciliation_service.list_reconciliations(
        ReconciliationFilter(
            account_id=card.id,
            status=ReconciliationStatus.MATCHED,
        )
    )
    assert only_matched.total == 1
    assert only_matched.reconciliations[0].id == matched.id


def test_reconciliation_rejects_archived_account_invalid_range_and_missing_account(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Архивная", account_type=AccountType.BANK_CARD)
    )
    env.account_service.archive_account(card.id)

    with pytest.raises(BusinessRuleError) as arch_exc:
        env.reconciliation_service.create_reconciliation(
            ReconciliationCreate(
                account_id=card.id,
                reconciliation_date=date(2026, 12, 1),
                actual_balance=Decimal("0.00"),
            )
        )
    assert arch_exc.value.code == "ACCOUNT_ARCHIVED"

    with pytest.raises(BusinessRuleError) as date_exc:
        env.reconciliation_service.list_reconciliations(
            ReconciliationFilter(
                date_from=date(2026, 12, 10),
                date_to=date(2026, 12, 1),
            )
        )
    assert date_exc.value.code == "INVALID_DATE_RANGE"

    with pytest.raises(NotFoundError):
        env.reconciliation_service.list_account_reconciliations(999999)


def test_reconciliations_api_endpoints(client: TestClient, db_session: Session) -> None:
    account_service = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    card = account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("8300.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )

    create_resp = client.post(
        "/api/v1/reconciliations",
        json={
            "account_id": card.id,
            "reconciliation_date": "2026-12-10",
            "actual_balance": "7600.00",
            "note": "Проверка",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["difference"] == "-700.00"
    assert create_resp.json()["status"] == "discrepancy"

    list_resp = client.get(
        "/api/v1/reconciliations",
        params={"account_id": card.id, "status": "discrepancy"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    account_hist_resp = client.get(f"/api/v1/accounts/{card.id}/reconciliations")
    assert account_hist_resp.status_code == 200
    assert account_hist_resp.json()["total"] == 1

    assert client.get("/api/v1/accounts/999999/reconciliations").status_code == 404
