from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import FinancialOperation, ImportRow, Transfer

pytestmark = pytest.mark.integration


def _create_account(
    client: TestClient,
    name: str,
    account_type: str = "bank_card",
    opening_balance: str | None = None,
    opening_balance_date: str | None = "2026-12-01",
) -> dict:
    payload: dict[str, object] = {"name": name, "account_type": account_type}
    if opening_balance is not None:
        payload["opening_balance"] = opening_balance
        payload["opening_balance_date"] = opening_balance_date
    resp = client.post("/api/v1/accounts", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_category(
    client: TestClient,
    name: str,
    category_type: str | None = None,
    parent_id: int | None = None,
) -> dict:
    payload: dict[str, object] = {"name": name}
    if category_type is not None:
        payload["category_type"] = category_type
    if parent_id is not None:
        payload["parent_id"] = parent_id
    resp = client.post("/api/v1/categories", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_operation(
    client: TestClient,
    *,
    operation_type: str,
    amount: str,
    operation_date: str,
    account_id: int,
    category_id: int,
    comment: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "operation_type": operation_type,
        "amount": amount,
        "operation_date": operation_date,
        "account_id": account_id,
        "category_id": category_id,
    }
    if comment is not None:
        payload["comment"] = comment
    resp = client.post("/api/v1/operations", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_at01_create_account_with_opening_balance(
    pg_client: TestClient,
    pg_session: Session,
) -> None:
    account = _create_account(pg_client, "Карта", opening_balance="10000.00")
    assert account["balance"] == "10000.00"
    assert account["currency"] == "RUB"

    ops = list(
        pg_session.scalars(
            select(FinancialOperation).where(FinancialOperation.account_id == account["id"])
        ).all()
    )
    assert len(ops) == 1
    assert ops[0].operation_type == "opening_balance"
    assert ops[0].amount == Decimal("10000.00")


def test_at02_add_income_updates_balance_and_analytics(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта")
    salary = _create_category(pg_client, "Зарплата", category_type="income")

    _create_operation(
        pg_client,
        operation_type="income",
        amount="60000.00",
        operation_date="2026-12-05",
        account_id=card["id"],
        category_id=salary["id"],
    )

    bal = pg_client.get(f"/api/v1/accounts/{card['id']}/balance")
    assert bal.status_code == 200
    assert bal.json()["balance"] == "60000.00"

    summary = pg_client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
    )
    assert summary.status_code == 200
    assert summary.json()["income"] == "60000.00"
    assert summary.json()["expense"] == "0.00"
    assert summary.json()["net_amount"] == "60000.00"


def test_at03_expense_expression_saves_computed_amount(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="1000.00")
    food = _create_category(pg_client, "Еда", category_type="expense")

    created = _create_operation(
        pg_client,
        operation_type="expense",
        amount="350+120+90",
        operation_date="2026-12-05",
        account_id=card["id"],
        category_id=food["id"],
    )
    assert created["operation"]["amount"] == "560.00"

    bal = pg_client.get(f"/api/v1/accounts/{card['id']}/balance")
    assert bal.status_code == 200
    assert bal.json()["balance"] == "440.00"


def test_at04_rename_parent_category_keeps_history_links(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта")
    parent = _create_category(pg_client, "Транспорт", category_type="expense")
    child = _create_category(pg_client, "Такси", parent_id=parent["id"])

    op = _create_operation(
        pg_client,
        operation_type="expense",
        amount="450.00",
        operation_date="2026-12-05",
        account_id=card["id"],
        category_id=parent["id"],
    )

    renamed = pg_client.patch(
        f"/api/v1/categories/{parent['id']}",
        json={"name": "Поездки"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Поездки"

    fetched_op = pg_client.get(f"/api/v1/operations/{op['operation']['id']}")
    assert fetched_op.status_code == 200
    assert fetched_op.json()["category_id"] == parent["id"]
    assert fetched_op.json()["category_name"] == "Поездки"

    fetched_child = pg_client.get(f"/api/v1/categories/{child['id']}")
    assert fetched_child.status_code == 200
    assert fetched_child.json()["parent_id"] == parent["id"]


def test_at05_category_delete_unavailable_and_deactivate_blocks_children(
    pg_client: TestClient,
) -> None:
    card = _create_account(pg_client, "Карта")
    parent = _create_category(pg_client, "Развлечения", category_type="expense")
    child = _create_category(pg_client, "Кино", parent_id=parent["id"])

    assert pg_client.delete(f"/api/v1/categories/{parent['id']}").status_code == 405

    deact = pg_client.post(f"/api/v1/categories/{parent['id']}/deactivate")
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    child_resp = pg_client.get(f"/api/v1/categories/{child['id']}")
    assert child_resp.json()["is_effectively_active"] is False

    op_resp = pg_client.post(
        "/api/v1/operations",
        json={
            "operation_type": "expense",
            "amount": "300.00",
            "operation_date": "2026-12-06",
            "account_id": card["id"],
            "category_id": child["id"],
        },
    )
    assert op_resp.status_code == 422
    assert op_resp.json()["error"]["code"] == "CATEGORY_INACTIVE"


def test_at06_transfer_creates_pair_and_does_not_affect_income_expense(
    pg_client: TestClient,
    pg_session: Session,
) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="5000.00")
    cash = _create_account(pg_client, "Наличные", opening_balance="1000.00")

    tr_resp = pg_client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": card["id"],
            "target_account_id": cash["id"],
            "amount": "1000.00",
            "operation_date": "2026-12-05",
            "comment": "Снятие",
        },
    )
    assert tr_resp.status_code == 201
    transfer_id = tr_resp.json()["id"]

    assert pg_session.scalar(select(func.count(Transfer.id))) == 1
    linked = list(
        pg_session.scalars(
            select(FinancialOperation).where(FinancialOperation.transfer_id == transfer_id)
        ).all()
    )
    assert len(linked) == 2
    assert {op.operation_type for op in linked} == {"transfer_out", "transfer_in"}
    assert all(op.amount == Decimal("1000.00") for op in linked)
    assert all(op.category_id is None for op in linked)

    assert pg_client.get(f"/api/v1/accounts/{card['id']}/balance").json()["balance"] == "4000.00"
    assert pg_client.get(f"/api/v1/accounts/{cash['id']}/balance").json()["balance"] == "2000.00"

    summary = pg_client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
    ).json()
    assert summary["income"] == "0.00"
    assert summary["expense"] == "0.00"
    assert summary["net_amount"] == "0.00"


def test_at07_csv_partial_import_preview_duplicates_and_budget_recalc(
    pg_client: TestClient,
    pg_session: Session,
) -> None:
    card = _create_account(pg_client, "Карта")
    food = _create_category(pg_client, "Продукты", category_type="expense")
    _create_operation(
        pg_client,
        operation_type="expense",
        amount="350.00",
        operation_date="2026-12-01",
        account_id=card["id"],
        category_id=food["id"],
        comment="Уже в БД",
    )

    period_resp = pg_client.post(
        "/api/v1/budgets/periods",
        json={
            "period_type": "month",
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
        },
    )
    assert period_resp.status_code == 201
    period_id = period_resp.json()["id"]
    pg_client.put(
        f"/api/v1/budgets/periods/{period_id}/plans",
        json={"category_id": food["id"], "planned_amount": "1000.00"},
    )

    csv_bytes = (
        "Дата;Сумма;Тип;Счёт;Категория;Комментарий\r\n"
        "2026-12-02;200,00;expense;Карта;Продукты;Кофе\r\n"
        "2026-12-01;350,00;expense;Карта;Продукты;Дубль с БД\r\n"
        "2026-12-02;200,00;expense;Карта;Продукты;Дубль в файле\r\n"
        "не-дата;100,00;expense;Карта;Продукты;Ошибка\r\n"
    ).encode("utf-8-sig")

    upload = pg_client.post(
        "/api/v1/imports/upload",
        files={"file": ("import.csv", csv_bytes, "text/csv")},
    )
    assert upload.status_code == 201
    batch_id = upload.json()["id"]

    mapped = pg_client.post(
        f"/api/v1/imports/{batch_id}/mapping",
        json={
            "column_mapping": {
                "date": "Дата",
                "amount": "Сумма",
                "operation_type": "Тип",
                "account": "Счёт",
                "category": "Категория",
                "comment": "Комментарий",
            }
        },
    )
    assert mapped.status_code == 200

    preview = pg_client.get(f"/api/v1/imports/{batch_id}/preview")
    assert preview.status_code == 200
    assert preview.json()["summary"]["valid"] == 1
    assert preview.json()["summary"]["duplicate"] == 2
    assert preview.json()["summary"]["error"] == 1

    committed = pg_client.post(f"/api/v1/imports/{batch_id}/commit")
    assert committed.status_code == 200
    assert committed.json()["import_status"] == "partial"
    assert committed.json()["summary"]["imported"] == 1
    assert committed.json()["summary"]["duplicate"] == 2
    assert committed.json()["summary"]["error"] == 1

    imported_rows = list(
        pg_session.scalars(
            select(ImportRow).where(
                ImportRow.import_batch_id == batch_id,
                ImportRow.row_status == "imported",
            )
        ).all()
    )
    assert len(imported_rows) == 1
    assert imported_rows[0].financial_operation_id is not None

    plan_fact = pg_client.get(f"/api/v1/budgets/periods/{period_id}/plan-fact").json()
    assert plan_fact["total_actual"] == "550.00"


def test_at08_and_at09_budget_limit_exceeded_and_uniqueness(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта")
    food = _create_category(pg_client, "Еда", category_type="expense")

    period_payload = {
        "period_type": "month",
        "date_from": "2026-12-01",
        "date_to": "2026-12-31",
    }
    period_resp = pg_client.post("/api/v1/budgets/periods", json=period_payload)
    assert period_resp.status_code == 201
    period_id = period_resp.json()["id"]

    # AT-09: duplicate period forbidden
    dup_resp = pg_client.post("/api/v1/budgets/periods", json=period_payload)
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "PERIOD_ALREADY_EXISTS"

    pg_client.put(
        f"/api/v1/budgets/periods/{period_id}/plans",
        json={"category_id": food["id"], "planned_amount": "5000.00"},
    )
    _create_operation(
        pg_client,
        operation_type="expense",
        amount="5500.00",
        operation_date="2026-12-10",
        account_id=card["id"],
        category_id=food["id"],
    )

    pf = pg_client.get(f"/api/v1/budgets/periods/{period_id}/plan-fact").json()
    assert pf["total_actual"] == "5500.00"
    assert pf["total_exceeded"] == "500.00"
    assert pf["items"][0]["is_exceeded"] is True
    assert pf["items"][0]["variance_amount"] == "-500.00"
    assert pf["items"][0]["execution_percent"] == "110.00"


def test_at10_reconciliation_without_autocorrection(
    pg_client: TestClient,
    pg_session: Session,
) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="8300.00")
    ops_before = pg_session.scalar(select(func.count(FinancialOperation.id)))

    rec = pg_client.post(
        "/api/v1/reconciliations",
        json={
            "account_id": card["id"],
            "reconciliation_date": "2026-12-10",
            "actual_balance": "7600.00",
            "note": "Сверка",
        },
    )
    assert rec.status_code == 201
    assert rec.json()["calculated_balance"] == "8300.00"
    assert rec.json()["actual_balance"] == "7600.00"
    assert rec.json()["difference"] == "-700.00"
    assert rec.json()["status"] == "discrepancy"

    ops_after = pg_session.scalar(select(func.count(FinancialOperation.id)))
    assert ops_after == ops_before
    assert pg_client.get(f"/api/v1/accounts/{card['id']}/balance").json()["balance"] == "8300.00"


def test_at11_and_at12_analytics_and_operation_recalculation(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="10000.00")
    cash = _create_account(pg_client, "Наличные")
    salary = _create_category(pg_client, "Зарплата", category_type="income")
    food = _create_category(pg_client, "Еда", category_type="expense")

    period_id = pg_client.post(
        "/api/v1/budgets/periods",
        json={
            "period_type": "month",
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
        },
    ).json()["id"]
    pg_client.put(
        f"/api/v1/budgets/periods/{period_id}/plans",
        json={"category_id": food["id"], "planned_amount": "3000.00"},
    )

    _create_operation(
        pg_client,
        operation_type="income",
        amount="20000.00",
        operation_date="2026-12-02",
        account_id=card["id"],
        category_id=salary["id"],
    )
    exp = _create_operation(
        pg_client,
        operation_type="expense",
        amount="1000.00",
        operation_date="2026-12-03",
        account_id=card["id"],
        category_id=food["id"],
    )
    pg_client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": card["id"],
            "target_account_id": cash["id"],
            "amount": "5000.00",
            "operation_date": "2026-12-04",
        },
    )

    params = {"date_from": "2026-12-01", "date_to": "2026-12-31"}
    assert pg_client.get("/api/v1/analytics/summary", params=params).json() == {
        "date_from": "2026-12-01",
        "date_to": "2026-12-31",
        "account_ids": None,
        "income": "20000.00",
        "expense": "1000.00",
        "net_amount": "19000.00",
        "has_data": True,
    }
    by_cat = pg_client.get("/api/v1/analytics/by-category", params=params).json()
    assert by_cat["income"][0]["share_percent"] == "100.00"
    assert by_cat["expense"][0]["share_percent"] == "100.00"
    dynamics = pg_client.get(
        "/api/v1/analytics/dynamics",
        params={**params, "granularity": "day"},
    ).json()
    assert len(dynamics["points"]) == 2

    # AT-12: update operation recalculates balance, budget, analytics
    exp_id = exp["operation"]["id"]
    assert (
        pg_client.patch(f"/api/v1/operations/{exp_id}", json={"amount": "1500.00"}).status_code
        == 200
    )
    assert pg_client.get(f"/api/v1/accounts/{card['id']}/balance").json()["balance"] == "23500.00"
    assert (
        pg_client.get(f"/api/v1/budgets/periods/{period_id}/plan-fact").json()["total_actual"]
        == "1500.00"
    )
    assert pg_client.get("/api/v1/analytics/summary", params=params).json()["expense"] == "1500.00"

    # AT-12: delete operation recalculates balance, budget, analytics
    assert pg_client.delete(f"/api/v1/operations/{exp_id}").status_code == 204
    assert pg_client.get(f"/api/v1/accounts/{card['id']}/balance").json()["balance"] == "25000.00"
    assert (
        pg_client.get(f"/api/v1/budgets/periods/{period_id}/plan-fact").json()["total_actual"]
        == "0.00"
    )
    assert pg_client.get("/api/v1/analytics/summary", params=params).json()["expense"] == "0.00"


def test_at13_self_transfer_rejected_without_db_changes(
    pg_client: TestClient,
    pg_session: Session,
) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="5000.00")
    resp = pg_client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": card["id"],
            "target_account_id": card["id"],
            "amount": "500.00",
            "operation_date": "2026-12-05",
        },
    )
    assert resp.status_code == 422
    assert pg_session.scalar(select(func.count(Transfer.id))) == 0
    assert pg_client.get(f"/api/v1/accounts/{card['id']}/balance").json()["balance"] == "5000.00"


def test_at14_expense_with_income_category_rejected(pg_client: TestClient) -> None:
    card = _create_account(pg_client, "Карта")
    salary = _create_category(pg_client, "Зарплата", category_type="income")

    resp = pg_client.post(
        "/api/v1/operations",
        json={
            "operation_type": "expense",
            "amount": "100.00",
            "operation_date": "2026-12-05",
            "account_id": card["id"],
            "category_id": salary["id"],
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "CATEGORY_TYPE_MISMATCH"


def test_at15_archive_account_preserves_history_and_excludes_from_new_ops(
    pg_client: TestClient,
) -> None:
    card = _create_account(pg_client, "Карта", opening_balance="3000.00")
    food = _create_category(pg_client, "Еда", category_type="expense")
    op = _create_operation(
        pg_client,
        operation_type="expense",
        amount="500.00",
        operation_date="2026-12-02",
        account_id=card["id"],
        category_id=food["id"],
    )

    arch = pg_client.post(f"/api/v1/accounts/{card['id']}/archive")
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True

    assert pg_client.get("/api/v1/accounts", params={"is_archived": False}).json() == []
    assert pg_client.get(f"/api/v1/operations/{op['operation']['id']}").status_code == 200

    blocked = pg_client.post(
        "/api/v1/operations",
        json={
            "operation_type": "expense",
            "amount": "100.00",
            "operation_date": "2026-12-03",
            "account_id": card["id"],
            "category_id": food["id"],
        },
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "ACCOUNT_ARCHIVED"
