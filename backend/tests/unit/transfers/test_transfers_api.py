from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.enums import AccountType
from app.db.session import get_db
from app.main import app
from app.repositories.account_repo import AccountRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.transfer import TransferCreate, TransferUpdate
from app.services.account_service import AccountService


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


def _seed_accounts(db_session: Session):
    acc_svc = AccountService(
        db=db_session,
        repo=AccountRepository(db_session),
        operation_repo=OperationRepository(db_session),
    )
    card = acc_svc.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("5000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    cash = acc_svc.create_account(
        AccountCreate(
            name="Наличные",
            account_type=AccountType.CASH,
            opening_balance=Decimal("1000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    savings = acc_svc.create_account(
        AccountCreate(
            name="Накопительный",
            account_type=AccountType.SAVINGS,
            opening_balance=Decimal("2000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    return card, cash, savings


def test_transfer_schemas_validate_accounts_amount_and_update_fields() -> None:
    with pytest.raises(ValidationError):
        TransferCreate(
            source_account_id=1,
            target_account_id=1,
            amount=Decimal("100.00"),
            operation_date=date(2026, 2, 10),
        )

    with pytest.raises(ValidationError):
        TransferCreate(
            source_account_id=1,
            target_account_id=2,
            amount=True,  # type: ignore[arg-type]
            operation_date=date(2026, 2, 10),
        )

    with pytest.raises(ValidationError):
        TransferUpdate()

    with pytest.raises(ValidationError):
        TransferUpdate(amount=None)

    with pytest.raises(ValidationError):
        TransferUpdate(source_account_id=None)

    clear_comment = TransferUpdate(comment="  ")
    assert clear_comment.comment is None
    assert "comment" in clear_comment.model_fields_set


def test_transfers_router_crud_and_validation(
    client: TestClient,
    db_session: Session,
) -> None:
    card, cash, savings = _seed_accounts(db_session)

    # Empty list initially
    empty_list = client.get("/api/v1/transfers")
    assert empty_list.status_code == 200
    assert empty_list.json() == []

    # Same account rejected (AT-13)
    same_acc_resp = client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": card.id,
            "target_account_id": card.id,
            "amount": "100.00",
            "operation_date": "2026-02-10",
        },
    )
    assert same_acc_resp.status_code == 422
    assert same_acc_resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Create transfer (AT-06)
    create_resp = client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": card.id,
            "target_account_id": cash.id,
            "amount": "1000.00",
            "operation_date": "2026-02-10",
            "comment": "Снятие наличных",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    transfer_id = created["id"]
    assert created["source_account_id"] == card.id
    assert created["target_account_id"] == cash.id
    assert created["amount"] == "1000.00"
    assert created["comment"] == "Снятие наличных"
    assert len(created["operations"]) == 2

    # List returns created transfer
    list_resp = client.get("/api/v1/transfers")
    assert list_resp.status_code == 200
    assert [item["id"] for item in list_resp.json()] == [transfer_id]

    # Get by ID
    get_resp = client.get(f"/api/v1/transfers/{transfer_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == transfer_id

    # Patch: reject partial update making source == target
    bad_patch = client.patch(
        f"/api/v1/transfers/{transfer_id}",
        json={"source_account_id": cash.id},
    )
    assert bad_patch.status_code == 422
    assert bad_patch.json()["error"]["code"] == "TRANSFER_SAME_ACCOUNT"

    # Patch: reject empty body
    empty_patch = client.patch(f"/api/v1/transfers/{transfer_id}", json={})
    assert empty_patch.status_code == 422
    assert empty_patch.json()["error"]["code"] == "VALIDATION_ERROR"

    # Patch: update target account, amount, date, and clear comment
    patch_resp = client.patch(
        f"/api/v1/transfers/{transfer_id}",
        json={
            "target_account_id": savings.id,
            "amount": 500,
            "operation_date": "2026-02-12",
            "comment": "",
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["target_account_id"] == savings.id
    assert patched["target_account_name"] == "Накопительный"
    assert patched["amount"] == "500.00"
    assert patched["operation_date"] == "2026-02-12"
    assert patched["comment"] is None

    # Check balances via accounts API
    card_balance = client.get(
        f"/api/v1/accounts/{card.id}/balance",
        params={"as_of_date": "2026-02-12"},
    )
    assert card_balance.json()["balance"] == "4500.00"
    savings_balance = client.get(
        f"/api/v1/accounts/{savings.id}/balance",
        params={"as_of_date": "2026-02-12"},
    )
    assert savings_balance.json()["balance"] == "2500.00"

    # Delete transfer
    del_resp = client.delete(f"/api/v1/transfers/{transfer_id}")
    assert del_resp.status_code == 204

    missing_resp = client.get(f"/api/v1/transfers/{transfer_id}")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "TRANSFER_NOT_FOUND"
