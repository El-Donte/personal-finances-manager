from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.enums import AccountType, OperationType
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.repositories.account_repo import AccountRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.transfer import TransferCreate, TransferUpdate
from app.services.account_service import AccountService
from app.services.transfer_service import TransferService


@pytest.fixture()
def transfer_services(db_session: Session):
    account_repo = AccountRepository(db_session)
    operation_repo = OperationRepository(db_session)
    transfer_repo = TransferRepository(db_session)

    account_service = AccountService(
        db=db_session,
        repo=account_repo,
        operation_repo=operation_repo,
    )
    transfer_service = TransferService(
        db=db_session,
        repo=transfer_repo,
        operation_repo=operation_repo,
        account_service=account_service,
    )
    return {
        "db": db_session,
        "account_service": account_service,
        "transfer_service": transfer_service,
        "transfer_repo": transfer_repo,
    }


def _create_accounts(account_service: AccountService):
    source = account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("5000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    target = account_service.create_account(
        AccountCreate(
            name="Наличные",
            account_type=AccountType.CASH,
            opening_balance=Decimal("1000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )
    return source, target


def test_create_transfer_commits_and_updates_balances(transfer_services) -> None:
    db: Session = transfer_services["db"]
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]
    tr_repo: TransferRepository = transfer_services["transfer_repo"]

    source, target = _create_accounts(acc_svc)

    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=source.id,
            target_account_id=target.id,
            amount=Decimal("1000.00"),
            operation_date=date(2026, 2, 10),
            comment="Снятие наличных",
        )
    )

    assert created.source_account_id == source.id
    assert created.target_account_id == target.id
    assert created.source_account_name == "Карта"
    assert created.target_account_name == "Наличные"
    assert created.amount == Decimal("1000.00")
    assert created.comment == "Снятие наличных"
    assert len(created.operations) == 2

    # Rollback ensures data was actually committed (not just flushed)
    db.rollback()
    persisted = tr_repo.get_by_id(created.id)
    assert persisted is not None
    assert len(persisted.operations) == 2

    assert acc_svc.get_balance(source.id, date(2026, 2, 10)).balance == Decimal("4000.00")
    assert acc_svc.get_balance(target.id, date(2026, 2, 10)).balance == Decimal("2000.00")


def test_to_read_resolves_accounts_regardless_of_operations_order(transfer_services) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]
    tr_repo: TransferRepository = transfer_services["transfer_repo"]

    source, target = _create_accounts(acc_svc)
    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=source.id,
            target_account_id=target.id,
            amount=Decimal("500.00"),
            operation_date=date(2026, 2, 10),
        )
    )

    transfer = tr_repo.get_by_id(created.id)
    assert transfer is not None
    # Force reverse order: [transfer_in, transfer_out]
    transfer.operations.sort(
        key=lambda op: 0 if op.operation_type == OperationType.TRANSFER_IN.value else 1
    )

    mapped = tr_svc._to_read(transfer)
    assert mapped.source_account_id == source.id
    assert mapped.target_account_id == target.id
    assert mapped.source_account_name == "Карта"
    assert mapped.target_account_name == "Наличные"
    assert [op.operation_type for op in mapped.operations] == [
        OperationType.TRANSFER_OUT,
        OperationType.TRANSFER_IN,
    ]


def test_create_transfer_rejects_same_account_and_archived_or_missing(transfer_services) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]

    source, target = _create_accounts(acc_svc)

    same_acc_payload = TransferCreate.model_construct(
        source_account_id=source.id,
        target_account_id=source.id,
        amount=Decimal("100.00"),
        operation_date=date(2026, 2, 10),
        comment=None,
    )
    with pytest.raises(BusinessRuleError):
        tr_svc.create_transfer(same_acc_payload)

    with pytest.raises(NotFoundError):
        tr_svc.create_transfer(
            TransferCreate(
                source_account_id=source.id,
                target_account_id=99999,
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 10),
            )
        )

    acc_svc.archive_account(target.id)
    with pytest.raises(BusinessRuleError) as exc_arch:
        tr_svc.create_transfer(
            TransferCreate(
                source_account_id=source.id,
                target_account_id=target.id,
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 10),
            )
        )
    assert exc_arch.value.code == "ACCOUNT_ARCHIVED"


def test_update_transfer_updates_all_fields_syncs_operations_and_balances(
    transfer_services,
) -> None:
    db: Session = transfer_services["db"]
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]
    tr_repo: TransferRepository = transfer_services["transfer_repo"]

    card, cash = _create_accounts(acc_svc)
    savings = acc_svc.create_account(
        AccountCreate(
            name="Накопительный",
            account_type=AccountType.SAVINGS,
            opening_balance=Decimal("2000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )

    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("1000.00"),
            operation_date=date(2026, 2, 10),
            comment="Старый",
        )
    )

    updated = tr_svc.update_transfer(
        created.id,
        TransferUpdate(
            source_account_id=savings.id,
            target_account_id=card.id,
            amount=Decimal("500.00"),
            operation_date=date(2026, 2, 12),
            comment="  Новый комментарий  ",
        ),
    )

    assert updated.id == created.id
    assert updated.source_account_id == savings.id
    assert updated.target_account_id == card.id
    assert updated.source_account_name == "Накопительный"
    assert updated.target_account_name == "Карта"
    assert updated.amount == Decimal("500.00")
    assert updated.operation_date == date(2026, 2, 12)
    assert updated.comment == "Новый комментарий"
    assert [op.operation_type for op in updated.operations] == [
        OperationType.TRANSFER_OUT,
        OperationType.TRANSFER_IN,
    ]
    for op in updated.operations:
        assert op.transfer_id == created.id
        assert op.category_id is None
        assert op.amount == Decimal("500.00")
        assert op.operation_date == date(2026, 2, 12)
        assert op.comment == "Новый комментарий"

    # Rollback ensures changes were committed and no duplicate transfer was created
    db.rollback()
    assert len(tr_repo.list_transfers()) == 1
    persisted = tr_repo.get_by_id(created.id)
    assert persisted is not None
    assert persisted.comment == "Новый комментарий"

    assert acc_svc.get_balance(card.id, date(2026, 2, 10)).balance == Decimal("5000.00")
    assert acc_svc.get_balance(cash.id, date(2026, 2, 10)).balance == Decimal("1000.00")
    assert acc_svc.get_balance(savings.id, date(2026, 2, 10)).balance == Decimal("2000.00")

    assert acc_svc.get_balance(card.id, date(2026, 2, 12)).balance == Decimal("5500.00")
    assert acc_svc.get_balance(cash.id, date(2026, 2, 12)).balance == Decimal("1000.00")
    assert acc_svc.get_balance(savings.id, date(2026, 2, 12)).balance == Decimal("1500.00")


def test_update_transfer_partial_updates_swap_accounts_and_clear_comment(
    transfer_services,
) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]

    card, cash = _create_accounts(acc_svc)
    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("1000.00"),
            operation_date=date(2026, 2, 10),
            comment="Снятие",
        )
    )

    # Update only amount -> preserves accounts, date, and comment
    amount_updated = tr_svc.update_transfer(
        created.id,
        TransferUpdate(amount=Decimal("750.00")),
    )
    assert amount_updated.source_account_id == card.id
    assert amount_updated.target_account_id == cash.id
    assert amount_updated.operation_date == date(2026, 2, 10)
    assert amount_updated.comment == "Снятие"
    assert amount_updated.amount == Decimal("750.00")
    assert [op.comment for op in amount_updated.operations] == ["Снятие", "Снятие"]

    # Swap source and target accounts
    swapped = tr_svc.update_transfer(
        created.id,
        TransferUpdate(source_account_id=cash.id, target_account_id=card.id),
    )
    assert swapped.source_account_id == cash.id
    assert swapped.target_account_id == card.id
    assert swapped.source_account_name == "Наличные"
    assert swapped.target_account_name == "Карта"
    assert acc_svc.get_balance(card.id, date(2026, 2, 10)).balance == Decimal("5750.00")
    assert acc_svc.get_balance(cash.id, date(2026, 2, 10)).balance == Decimal("250.00")

    # Clear comment -> transfer.comment becomes None, operation comments fall back to defaults
    cleared = tr_svc.update_transfer(created.id, TransferUpdate(comment="   "))
    assert cleared.comment is None
    assert [op.comment for op in cleared.operations] == [
        "Исходящий перевод",
        "Входящий перевод",
    ]


def test_update_transfer_validates_not_found_accounts_amount_and_archived(
    transfer_services,
) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]

    card, cash = _create_accounts(acc_svc)
    savings = acc_svc.create_account(
        AccountCreate(
            name="Накопительный",
            account_type=AccountType.SAVINGS,
            opening_balance=Decimal("2000.00"),
            opening_balance_date=date(2026, 1, 1),
        )
    )

    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("400.00"),
            operation_date=date(2026, 2, 10),
            comment="Исходный",
        )
    )

    with pytest.raises(NotFoundError) as exc_not_found:
        tr_svc.update_transfer(99999, TransferUpdate(amount=Decimal("100.00")))
    assert exc_not_found.value.code == "TRANSFER_NOT_FOUND"

    # Changing only source_account_id to existing target_account_id -> same account
    with pytest.raises(BusinessRuleError) as exc_same_src:
        tr_svc.update_transfer(created.id, TransferUpdate(source_account_id=cash.id))
    assert exc_same_src.value.code == "TRANSFER_SAME_ACCOUNT"

    # Changing only target_account_id to existing source_account_id -> same account
    with pytest.raises(BusinessRuleError) as exc_same_tgt:
        tr_svc.update_transfer(created.id, TransferUpdate(target_account_id=card.id))
    assert exc_same_tgt.value.code == "TRANSFER_SAME_ACCOUNT"

    # Changing to non-existent account -> NotFoundError
    with pytest.raises(NotFoundError) as exc_missing_acc:
        tr_svc.update_transfer(created.id, TransferUpdate(target_account_id=99999))
    assert exc_missing_acc.value.code == "ACCOUNT_NOT_FOUND"

    # Reject explicit None for non-nullable fields and empty payload when DTO bypassed
    for field_name in ("source_account_id", "target_account_id", "amount", "operation_date"):
        payload = TransferUpdate.model_construct(_fields_set={field_name}, **{field_name: None})
        with pytest.raises(BusinessRuleError) as exc_null:
            tr_svc.update_transfer(created.id, payload)
        assert exc_null.value.code == "VALIDATION_ERROR"

    with pytest.raises(BusinessRuleError) as exc_empty:
        tr_svc.update_transfer(created.id, TransferUpdate.model_construct())
    assert exc_empty.value.code == "VALIDATION_ERROR"

    # Reject invalid amount when DTO bypassed
    bad_amount_payload = TransferUpdate.model_construct(
        _fields_set={"amount"},
        amount=Decimal("-50.00"),
    )
    with pytest.raises(BusinessRuleError) as exc_bad_amt:
        tr_svc.update_transfer(created.id, bad_amount_payload)
    assert exc_bad_amt.value.code == "AMOUNT_MUST_BE_POSITIVE"

    # Reject changing to archived account
    acc_svc.archive_account(savings.id)
    with pytest.raises(BusinessRuleError) as exc_arch:
        tr_svc.update_transfer(created.id, TransferUpdate(target_account_id=savings.id))
    assert exc_arch.value.code == "ACCOUNT_ARCHIVED"

    # Verify original transfer was untouched after all failed updates
    current = tr_svc.get_transfer(created.id)
    assert current.source_account_id == card.id
    assert current.target_account_id == cash.id
    assert current.amount == Decimal("400.00")
    assert current.comment == "Исходный"

    # Updating amount/comment when an existing account is archived (without changing it) is allowed
    acc_svc.archive_account(cash.id)
    updated_on_archived = tr_svc.update_transfer(
        created.id,
        TransferUpdate(amount=Decimal("450.00"), comment="Уточнение"),
    )
    assert updated_on_archived.amount == Decimal("450.00")
    assert updated_on_archived.comment == "Уточнение"


def test_list_transfers_returns_transfers_newest_first(transfer_services) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]

    assert tr_svc.list_transfers() == []

    card, cash = _create_accounts(acc_svc)
    first = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("200.00"),
            operation_date=date(2026, 2, 1),
            comment="Первый",
        )
    )
    second = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=cash.id,
            target_account_id=card.id,
            amount=Decimal("150.00"),
            operation_date=date(2026, 2, 5),
            comment="Второй",
        )
    )

    items = tr_svc.list_transfers()
    assert [item.id for item in items] == [second.id, first.id]
    assert items[0].source_account_name == "Наличные"
    assert items[0].target_account_name == "Карта"
    assert items[1].amount == Decimal("200.00")


def test_get_transfer_returns_transfer_and_rejects_missing(transfer_services) -> None:
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]

    card, cash = _create_accounts(acc_svc)
    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("300.00"),
            operation_date=date(2026, 2, 10),
            comment="Проверка",
        )
    )

    fetched = tr_svc.get_transfer(created.id)
    assert fetched.id == created.id
    assert fetched.amount == Decimal("300.00")
    assert fetched.comment == "Проверка"
    assert [op.operation_type for op in fetched.operations] == [
        OperationType.TRANSFER_OUT,
        OperationType.TRANSFER_IN,
    ]

    with pytest.raises(NotFoundError) as exc_info:
        tr_svc.get_transfer(99999)
    assert exc_info.value.code == "TRANSFER_NOT_FOUND"


def test_delete_transfer_removes_transfer_and_operations_atomically(transfer_services) -> None:
    db: Session = transfer_services["db"]
    acc_svc: AccountService = transfer_services["account_service"]
    tr_svc: TransferService = transfer_services["transfer_service"]
    tr_repo: TransferRepository = transfer_services["transfer_repo"]

    card, cash = _create_accounts(acc_svc)
    created = tr_svc.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("1000.00"),
            operation_date=date(2026, 2, 10),
        )
    )
    assert acc_svc.get_balance(card.id, date(2026, 2, 10)).balance == Decimal("4000.00")
    assert acc_svc.get_balance(cash.id, date(2026, 2, 10)).balance == Decimal("2000.00")

    tr_svc.delete_transfer(created.id)

    # Rollback ensures deletion was committed
    db.rollback()
    assert tr_repo.get_by_id(created.id) is None
    assert acc_svc.get_balance(card.id, date(2026, 2, 10)).balance == Decimal("5000.00")
    assert acc_svc.get_balance(cash.id, date(2026, 2, 10)).balance == Decimal("1000.00")

    with pytest.raises(NotFoundError) as exc_info:
        tr_svc.delete_transfer(created.id)
    assert exc_info.value.code == "TRANSFER_NOT_FOUND"
