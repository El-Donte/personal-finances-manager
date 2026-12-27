from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType
from app.db.session import get_db
from app.main import app
from app.repositories.account_repo import AccountRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.operation import OperationCreate, OperationUpdate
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


def _seed_account_and_categories(db_session: Session):
    acc_svc = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    cat_svc = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    acc = acc_svc.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    expense_cat = cat_svc.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )
    income_cat = cat_svc.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    return acc, expense_cat, income_cat


def test_operation_schemas_reject_scientific_strings_bool_and_empty_or_null_updates() -> None:
    parsed = OperationCreate.model_validate_json(
        '{"operation_type": "expense", "amount": "1e2", '
        '"operation_date": "2026-02-01", "category_id": 1, "account_id": 1}'
    )
    assert isinstance(parsed.amount, str)
    assert parsed.amount == "1e2"

    with pytest.raises(ValidationError):
        OperationCreate(
            operation_type="expense",
            amount=True,  # type: ignore[arg-type]
            operation_date=date(2026, 2, 1),
            category_id=1,
            account_id=1,
        )

    with pytest.raises(ValidationError):
        OperationUpdate()

    with pytest.raises(ValidationError):
        OperationUpdate(amount=None)

    with pytest.raises(ValidationError):
        OperationUpdate(operation_date=None)

    # Clearing comment via None or "" must still be valid
    clear_comment = OperationUpdate(comment="")
    assert clear_comment.comment is None
    assert "comment" in clear_comment.model_fields_set


def test_operations_router_crud_and_evaluate_amount(
    client: TestClient,
    db_session: Session,
) -> None:
    acc, expense_cat, income_cat = _seed_account_and_categories(db_session)

    eval_resp = client.post("/api/v1/operations/evaluate-amount", json={"expression": "350+120+90"})
    assert eval_resp.status_code == 200
    assert eval_resp.json()["amount"] == "560.00"

    create_resp = client.post(
        "/api/v1/operations",
        json={
            "operation_type": "expense",
            "amount": "350+120+90",
            "operation_date": "2026-02-10",
            "comment": "Ужин",
            "category_id": expense_cat.id,
            "account_id": acc.id,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["operation"]["amount"] == "560.00"
    assert created["duplicate_warning"] is None
    op_id = created["operation"]["id"]

    # Scientific notation string rejected with INVALID_AMOUNT_EXPRESSION
    sci_resp = client.post(
        "/api/v1/operations",
        json={
            "operation_type": "expense",
            "amount": "1e2",
            "operation_date": "2026-02-10",
            "category_id": expense_cat.id,
            "account_id": acc.id,
        },
    )
    assert sci_resp.status_code == 422
    assert sci_resp.json()["error"]["code"] == "INVALID_AMOUNT_EXPRESSION"

    list_resp = client.get("/api/v1/operations", params={"operation_type": "expense"})
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    get_resp = client.get(f"/api/v1/operations/{op_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["comment"] == "Ужин"

    patch_resp = client.patch(
        f"/api/v1/operations/{op_id}",
        json={"amount": 700, "comment": ""},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["amount"] == "700.00"
    assert patch_resp.json()["comment"] is None

    empty_patch_resp = client.patch(f"/api/v1/operations/{op_id}", json={})
    assert empty_patch_resp.status_code == 422
    assert empty_patch_resp.json()["error"]["code"] == "VALIDATION_ERROR"

    del_resp = client.delete(f"/api/v1/operations/{op_id}")
    assert del_resp.status_code == 204

    missing_resp = client.get(f"/api/v1/operations/{op_id}")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "OPERATION_NOT_FOUND"


def test_operations_router_search_filters_comment_account_category_and_escapes_wildcards(
    client: TestClient,
    db_session: Session,
) -> None:
    acc_svc = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    cat_svc = CategoryService(db=db_session, repo=CategoryRepository(db_session))
    card = acc_svc.create_account(
        AccountCreate(
            name="AlfaCard",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("1000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    cash = acc_svc.create_account(
        AccountCreate(name="Наличные", account_type=AccountType.CASH)
    )
    food = cat_svc.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )
    salary = cat_svc.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )

    assert (
        client.post(
            "/api/v1/operations",
            json={
                "operation_type": "expense",
                "amount": "250.00",
                "operation_date": "2026-02-01",
                "comment": "Кофе 50%_off в Cafe",
                "category_id": food.id,
                "account_id": card.id,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/operations",
            json={
                "operation_type": "income",
                "amount": "50000.00",
                "operation_date": "2026-02-02",
                "comment": "Аванс",
                "category_id": salary.id,
                "account_id": cash.id,
            },
        ).status_code
        == 201
    )

    # Search by comment (case-insensitive ASCII + literal wildcards)
    by_comment = client.get("/api/v1/operations", params={"search": "cafe"})
    assert by_comment.status_code == 200
    assert by_comment.json()["total"] == 1
    assert by_comment.json()["operations"][0]["comment"] == "Кофе 50%_off в Cafe"

    by_wildcard = client.get("/api/v1/operations", params={"search": "50%_"})
    assert by_wildcard.status_code == 200
    assert by_wildcard.json()["total"] == 1

    no_wildcard_match = client.get("/api/v1/operations", params={"search": "%_"})
    assert no_wildcard_match.status_code == 200
    assert no_wildcard_match.json()["total"] == 1

    plain_wildcard_not_all = client.get("/api/v1/operations", params={"search": "%"})
    assert plain_wildcard_not_all.status_code == 200
    assert plain_wildcard_not_all.json()["total"] == 1

    # Search by account name includes opening_balance (category_id IS NULL)
    by_account = client.get("/api/v1/operations", params={"search": "alfacard"})
    assert by_account.status_code == 200
    assert by_account.json()["total"] == 2

    # Search by category name
    by_category = client.get("/api/v1/operations", params={"search": "Зарплата"})
    assert by_category.status_code == 200
    assert by_category.json()["total"] == 1
    assert by_category.json()["operations"][0]["category_name"] == "Зарплата"

    # Blank search returns all operations
    blank_search = client.get("/api/v1/operations", params={"search": "   "})
    assert blank_search.status_code == 200
    assert blank_search.json()["total"] == 3


def test_accounts_api_rejects_non_rub_currency(client: TestClient) -> None:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "USD Account",
            "account_type": "bank_card",
            "currency": "USD",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
