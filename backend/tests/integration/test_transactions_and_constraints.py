from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType, OperationType, PeriodType
from app.core.exceptions import ConflictError
from app.models import (
    BudgetPeriod,
    FinancialOperation,
    ImportBatch,
    ImportRow,
    Transfer,
)
from app.repositories.account_repo import AccountRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.import_repo import ImportRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPlanUpsert
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.import_data import ImportColumnMapping, ImportMappingRequest
from app.schemas.dto.operation import OperationCreate
from app.schemas.dto.transfer import TransferCreate, TransferUpdate
from app.services.account_service import AccountService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService
from app.services.import_service import ImportService
from app.services.operation_service import OperationService
from app.services.transfer_service import TransferService

pytestmark = pytest.mark.integration


def test_transfer_create_rolls_back_atomically_on_second_operation_failure(
    pg_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_repo = AccountRepository(pg_session)
    operation_repo = OperationRepository(pg_session)
    transfer_repo = TransferRepository(pg_session)
    account_service = AccountService(pg_session, account_repo, operation_repo)
    transfer_service = TransferService(
        pg_session, transfer_repo, operation_repo, account_service
    )

    acc1 = account_service.create_account(
        AccountCreate(
            name="Счёт 1",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("5000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    acc2 = account_service.create_account(
        AccountCreate(name="Счёт 2", account_type=AccountType.CASH)
    )

    original_add = operation_repo.add
    call_count = 0

    def failing_add(operation: FinancialOperation) -> FinancialOperation:
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            raise RuntimeError("Simulated DB failure on transfer_in")
        return original_add(operation)

    monkeypatch.setattr(operation_repo, "add", failing_add)

    with pytest.raises(RuntimeError, match="Simulated DB failure"):
        transfer_service.create_transfer(
            TransferCreate(
                source_account_id=acc1.id,
                target_account_id=acc2.id,
                amount=Decimal("1000.00"),
                operation_date=date(2026, 12, 5),
            )
        )

    assert pg_session.scalar(select(func.count(Transfer.id))) == 0
    assert (
        pg_session.scalar(
            select(func.count(FinancialOperation.id)).where(
                FinancialOperation.operation_type.in_(("transfer_in", "transfer_out"))
            )
        )
        == 0
    )
    assert account_service.get_balance(acc1.id, date(2026, 12, 5)).balance == Decimal("5000.00")
    assert account_service.get_balance(acc2.id, date(2026, 12, 5)).balance == Decimal("0.00")


def test_transfer_update_and_delete_are_atomic(
    pg_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_repo = AccountRepository(pg_session)
    operation_repo = OperationRepository(pg_session)
    transfer_repo = TransferRepository(pg_session)
    account_service = AccountService(pg_session, account_repo, operation_repo)
    transfer_service = TransferService(
        pg_session, transfer_repo, operation_repo, account_service
    )

    acc1 = account_service.create_account(
        AccountCreate(
            name="Счёт 1",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("5000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    acc2 = account_service.create_account(
        AccountCreate(name="Счёт 2", account_type=AccountType.CASH)
    )
    created = transfer_service.create_transfer(
        TransferCreate(
            source_account_id=acc1.id,
            target_account_id=acc2.id,
            amount=Decimal("1000.00"),
            operation_date=date(2026, 12, 5),
        )
    )

    def failing_commit() -> None:
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(pg_session, "commit", failing_commit)
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        transfer_service.update_transfer(
            created.id,
            TransferUpdate(amount=Decimal("2500.00")),
        )
    monkeypatch.undo()

    refetched = transfer_service.get_transfer(created.id)
    assert refetched.amount == Decimal("1000.00")
    assert account_service.get_balance(acc1.id, date(2026, 12, 5)).balance == Decimal("4000.00")
    assert account_service.get_balance(acc2.id, date(2026, 12, 5)).balance == Decimal("1000.00")

    transfer_service.delete_transfer(created.id)
    assert pg_session.scalar(select(func.count(Transfer.id))) == 0
    assert (
        pg_session.scalar(
            select(func.count(FinancialOperation.id)).where(
                FinancialOperation.transfer_id == created.id
            )
        )
        == 0
    )


def test_import_commit_uses_savepoint_so_single_row_failure_does_not_rollback_others(
    pg_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account_service = AccountService(
        pg_session, AccountRepository(pg_session), OperationRepository(pg_session)
    )
    category_service = CategoryService(pg_session, CategoryRepository(pg_session))
    budget_service = BudgetService(pg_session, BudgetRepository(pg_session), category_service)
    import_service = ImportService(
        db=pg_session,
        repo=ImportRepository(pg_session),
        account_service=account_service,
        category_service=category_service,
        budget_service=budget_service,
    )

    account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )

    csv_bytes = (
        "Дата;Сумма;Тип;Счёт;Категория;Комментарий\r\n"
        "2026-12-01;100,00;expense;Карта;Еда;OK-1\r\n"
        "2026-12-02;200,00;expense;Карта;Еда;FAIL-ROW\r\n"
        "2026-12-03;300,00;expense;Карта;Еда;OK-3\r\n"
    ).encode()

    uploaded = import_service.upload_csv("savepoint.csv", csv_bytes, content_type="text/csv")
    import_service.map_csv(
        uploaded.id,
        ImportMappingRequest(
            column_mapping=ImportColumnMapping(
                date="Дата",
                amount="Сумма",
                operation_type="Тип",
                account="Счёт",
                category="Категория",
                comment="Комментарий",
            )
        ),
    )

    original_flush = pg_session.flush

    def failing_flush(objects=None) -> None:
        if any(
            isinstance(obj, FinancialOperation) and obj.comment == "FAIL-ROW"
            for obj in pg_session.new
        ):
            raise IntegrityError("INSERT", {}, Exception("forced row failure"))
        original_flush(objects)

    monkeypatch.setattr(pg_session, "flush", failing_flush)

    committed = import_service.commit_batch(uploaded.id)
    assert committed.import_status.value == "partial"
    assert committed.summary.imported == 2
    assert committed.summary.error == 1

    rows = list(
        pg_session.scalars(
            select(ImportRow)
            .where(ImportRow.import_batch_id == uploaded.id)
            .order_by(ImportRow.row_number.asc())
        ).all()
    )
    assert [r.row_status for r in rows] == ["imported", "error", "imported"]
    assert rows[0].financial_operation_id is not None
    assert rows[1].financial_operation_id is None
    assert rows[2].financial_operation_id is not None

    # Verify JSONB persisted properly on PostgreSQL
    batch = pg_session.get(ImportBatch, uploaded.id)
    assert batch is not None
    assert isinstance(batch.column_mapping, dict)
    assert isinstance(rows[0].raw_data, dict)
    assert rows[0].raw_data["Комментарий"] == "OK-1"


def test_postgres_partial_unique_index_cyrillic_and_reuse_after_deactivation(
    pg_session: Session,
) -> None:
    cat_service = CategoryService(pg_session, CategoryRepository(pg_session))

    food = cat_service.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )
    with pytest.raises(ConflictError) as exc_info:
        cat_service.create_category(
            CategoryCreate(name="продукты", category_type=CategoryType.EXPENSE)
        )
    assert exc_info.value.code == "CATEGORY_NAME_DUPLICATE"

    cat_service.deactivate_category(food.id)
    recreated = cat_service.create_category(
        CategoryCreate(name="Продукты", category_type=CategoryType.EXPENSE)
    )
    assert recreated.id != food.id
    assert recreated.is_active is True


def test_postgres_check_constraints_and_numeric_precision(pg_session: Session) -> None:
    account_service = AccountService(
        pg_session, AccountRepository(pg_session), OperationRepository(pg_session)
    )
    category_service = CategoryService(pg_session, CategoryRepository(pg_session))
    budget_service = BudgetService(pg_session, BudgetRepository(pg_session), category_service)
    operation_service = OperationService(
        pg_session,
        OperationRepository(pg_session),
        account_service,
        category_service,
        budget_service,
    )

    card = account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    food = category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )

    # valid_links_by_operation_type CHECK constraint rejects expense without category_id
    with pytest.raises(IntegrityError):
        with pg_session.begin_nested():
            pg_session.add(
                FinancialOperation(
                    account_id=card.id,
                    category_id=None,
                    operation_type=OperationType.EXPENSE.value,
                    amount=Decimal("100.00"),
                    operation_date=date(2026, 12, 1),
                )
            )
            pg_session.flush()

    # valid_date_range CHECK constraint rejects date_to < date_from
    with pytest.raises(IntegrityError):
        with pg_session.begin_nested():
            pg_session.add(
                BudgetPeriod(
                    period_type=PeriodType.MONTH.value,
                    date_from=date(2026, 12, 31),
                    date_to=date(2026, 12, 1),
                )
            )
            pg_session.flush()

    # NUMERIC(6, 2) execution_percent does not overflow on huge overspend
    period = budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    budget_service.upsert_plan(
        period.id,
        BudgetPlanUpsert(category_id=food.id, planned_amount=Decimal("1.00")),
    )
    operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("500.00"),
            operation_date=date(2026, 12, 5),
            account_id=card.id,
            category_id=food.id,
        )
    )
    pf = budget_service.get_plan_fact(period.id)
    assert pf.items[0].execution_percent == Decimal("9999.99")
