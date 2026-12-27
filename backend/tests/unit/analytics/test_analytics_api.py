from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType
from app.db.session import get_db
from app.main import app
from app.repositories.account_repo import AccountRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.category import CategoryCreate
from app.services.account_service import AccountService
from app.services.category_service import CategoryService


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


def _seed_via_api(client: TestClient, db_session: Session) -> dict[str, int]:
    account_service = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    category_service = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    card = account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance="10000.00",
            opening_balance_date=date(2026, 12, 1),
        )
    )
    cash = account_service.create_account(
        AccountCreate(name="Наличные", account_type=AccountType.CASH)
    )
    salary = category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    food = category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )

    assert (
        client.post(
            "/api/v1/operations",
            json={
                "operation_type": "income",
                "amount": "50000.00",
                "operation_date": "2026-12-02",
                "account_id": card.id,
                "category_id": salary.id,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/operations",
            json={
                "operation_type": "expense",
                "amount": "2500.00",
                "operation_date": "2026-12-03",
                "account_id": cash.id,
                "category_id": food.id,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/transfers",
            json={
                "source_account_id": card.id,
                "target_account_id": cash.id,
                "amount": "3000.00",
                "operation_date": "2026-12-04",
            },
        ).status_code
        == 201
    )

    return {"card_id": card.id, "cash_id": cash.id}


def test_analytics_endpoints_return_expected_data(
    client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_via_api(client, db_session)

    summary_resp = client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
    )
    assert summary_resp.status_code == 200
    assert summary_resp.json() == {
        "date_from": "2026-12-01",
        "date_to": "2026-12-31",
        "account_ids": None,
        "income": "50000.00",
        "expense": "2500.00",
        "net_amount": "47500.00",
        "has_data": True,
    }

    # Repeated account_ids query param and deduplication
    filtered_resp = client.get(
        "/api/v1/analytics/summary",
        params=[
            ("date_from", "2026-12-01"),
            ("date_to", "2026-12-31"),
            ("account_ids", ids["cash_id"]),
            ("account_ids", ids["cash_id"]),
        ],
    )
    assert filtered_resp.status_code == 200
    filtered = filtered_resp.json()
    assert filtered["account_ids"] == [ids["cash_id"]]
    assert filtered["income"] == "0.00"
    assert filtered["expense"] == "2500.00"
    assert filtered["net_amount"] == "-2500.00"

    by_cat_resp = client.get(
        "/api/v1/analytics/by-category",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
    )
    assert by_cat_resp.status_code == 200
    by_cat = by_cat_resp.json()
    assert by_cat["total_income"] == "50000.00"
    assert by_cat["total_expense"] == "2500.00"
    assert by_cat["income"][0]["share_percent"] == "100.00"
    assert by_cat["expense"][0]["share_percent"] == "100.00"

    dynamics_resp = client.get(
        "/api/v1/analytics/dynamics",
        params={
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
            "granularity": "month",
        },
    )
    assert dynamics_resp.status_code == 200
    dynamics = dynamics_resp.json()
    assert dynamics["granularity"] == "month"
    assert dynamics["points"] == [
        {
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "income": "50000.00",
            "expense": "2500.00",
            "net_amount": "47500.00",
        }
    ]

    dashboard_resp = client.get(
        "/api/v1/dashboard",
        params={
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
            "as_of_date": "2026-12-10",
            "recent_limit": 2,
        },
    )
    assert dashboard_resp.status_code == 200
    dashboard = dashboard_resp.json()
    assert dashboard["summary"]["income"] == "50000.00"
    assert dashboard["summary"]["expense"] == "2500.00"
    assert dashboard["total_balance"] == "57500.00"
    assert dashboard["current_budget"] is None
    assert len(dashboard["recent_operations"]) == 2


def test_analytics_endpoints_empty_period(client: TestClient) -> None:
    params = {"date_from": "2025-01-01", "date_to": "2025-01-31"}

    summary = client.get("/api/v1/analytics/summary", params=params)
    assert summary.status_code == 200
    assert summary.json()["has_data"] is False
    assert summary.json()["income"] == "0.00"

    by_cat = client.get("/api/v1/analytics/by-category", params=params)
    assert by_cat.status_code == 200
    assert by_cat.json()["income"] == []
    assert by_cat.json()["expense"] == []

    dynamics = client.get("/api/v1/analytics/dynamics", params=params)
    assert dynamics.status_code == 200
    assert dynamics.json()["points"] == []


def test_analytics_endpoints_validation_errors(client: TestClient) -> None:
    invalid_date = client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2026-12-10", "date_to": "2026-12-01"},
    )
    assert invalid_date.status_code == 422
    assert invalid_date.json()["error"]["code"] == "INVALID_DATE_RANGE"

    invalid_account = client.get(
        "/api/v1/analytics/summary",
        params={"account_ids": 0},
    )
    assert invalid_account.status_code == 422
    assert invalid_account.json()["error"]["code"] == "VALIDATION_ERROR"

    invalid_granularity = client.get(
        "/api/v1/analytics/dynamics",
        params={"granularity": "quarter"},
    )
    assert invalid_granularity.status_code == 422
    assert invalid_granularity.json()["error"]["code"] == "VALIDATION_ERROR"

    invalid_limit = client.get(
        "/api/v1/dashboard",
        params={"recent_limit": 51},
    )
    assert invalid_limit.status_code == 422
    assert invalid_limit.json()["error"]["code"] == "VALIDATION_ERROR"
