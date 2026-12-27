from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType, OperationType
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models import FinancialOperation, Transfer
from app.repositories.account_repo import AccountRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.operation import OperationCreate, OperationFilter, OperationUpdate
from app.services.account_service import AccountService
from app.services.category_service import CategoryService
from app.services.operation_service import OperationService


class SpyBudgetService:
    def __init__(self) -> None:
        self.calls: list[tuple[int, date]] = []

    def recalculate_for_operation(self, category_id: int, operation_date: date) -> None:
        self.calls.append((category_id, operation_date))


@pytest.fixture()
def services(db_session: Session):
    account_repo = AccountRepository(db_session)
    category_repo = CategoryRepository(db_session)
    operation_repo = OperationRepository(db_session)

    account_service = AccountService(
        db=db_session,
        repo=account_repo,
        operation_repo=operation_repo,
    )
    category_service = CategoryService(db=db_session, repo=category_repo)
    budget_spy = SpyBudgetService()
    operation_service = OperationService(
        db=db_session,
        repo=operation_repo,
        account_service=account_service,
        category_service=category_service,
        budget_service=budget_spy,
    )
    return {
        "db": db_session,
        "account_service": account_service,
        "category_service": category_service,
        "operation_service": operation_service,
        "operation_repo": operation_repo,
        "budget_spy": budget_spy,
    }


def _setup_basics(services):
    acc_svc: AccountService = services["account_service"]
    cat_svc: CategoryService = services["category_service"]

    card = acc_svc.create_account(
        AccountCreate(
            name="Основная карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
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
    salary_cat = cat_svc.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    food_cat = cat_svc.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    cafe_subcat = cat_svc.create_category(
        CategoryCreate(name="Кафе", parent_id=food_cat.id)
    )
    return {
        "card": card,
        "cash": cash,
        "salary_cat": salary_cat,
        "food_cat": food_cat,
        "cafe_subcat": cafe_subcat,
    }


def test_repo_find_potential_duplicate_ids_excludes_given_id(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    op_repo: OperationRepository = services["operation_repo"]

    first = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("250.00"),
            operation_date=date(2026, 2, 10),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    )
    second = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("250.00"),
            operation_date=date(2026, 2, 10),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    )

    matches = op_repo.find_potential_duplicate_ids(
        account_id=data["card"].id,
        amount=Decimal("250.00"),
        operation_type=OperationType.EXPENSE.value,
        operation_date=date(2026, 2, 10),
        exclude_id=second.operation.id,
    )
    assert matches == [first.operation.id]


def test_create_income_updates_balance_and_skips_budget_recalc(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    res = op_svc.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("60000"),
            operation_date=date(2026, 2, 5),
            comment="  Аванс  ",
            category_id=data["salary_cat"].id,
            account_id=data["card"].id,
        )
    )

    assert res.duplicate_warning is None
    assert res.operation.operation_type == OperationType.INCOME
    assert res.operation.amount == Decimal("60000.00")
    assert res.operation.account_name == "Основная карта"
    assert res.operation.category_name == "Зарплата"
    assert res.operation.comment == "Аванс"
    assert acc_svc.get_balance(data["card"].id, date(2026, 2, 5)).balance == Decimal("70000.00")
    assert budget_spy.calls == []


def test_create_expense_with_expression_evaluates_and_triggers_budget_recalc(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    res = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount="350+120+90",
            operation_date=date(2026, 2, 6),
            category_id=data["cafe_subcat"].id,
            account_id=data["card"].id,
        )
    )

    assert res.operation.amount == Decimal("560.00")
    assert res.operation.category_name == "Кафе"
    assert acc_svc.get_balance(data["card"].id, date(2026, 2, 6)).balance == Decimal("9440.00")
    assert budget_spy.calls == [(data["cafe_subcat"].id, date(2026, 2, 6))]


def test_create_expense_allows_negative_account_balance(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]

    op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("1500.00"),
            operation_date=date(2026, 2, 6),
            category_id=data["food_cat"].id,
            account_id=data["cash"].id,
        )
    )

    assert acc_svc.get_balance(data["cash"].id, date(2026, 2, 6)).balance == Decimal("-500.00")


@pytest.mark.parametrize(
    "bad_amount",
    [
        Decimal("0"),
        Decimal("-10.00"),
        Decimal("0.001"),
        Decimal("NaN"),
        Decimal("1000000000000.00"),
        "100-100",
        "10/0",
        "abc",
        "",
    ],
)
def test_create_operation_rejects_invalid_amount(services, bad_amount) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]

    payload = OperationCreate.model_construct(
        operation_type="expense",
        amount=bad_amount,
        operation_date=date(2026, 2, 6),
        comment=None,
        category_id=data["food_cat"].id,
        account_id=data["card"].id,
    )
    with pytest.raises(BusinessRuleError):
        op_svc.create_operation(payload)


def test_create_operation_negative_huge_decimal_reports_must_be_positive(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]

    payload = OperationCreate.model_construct(
        operation_type="expense",
        amount=Decimal("-1e30"),
        operation_date=date(2026, 2, 6),
        comment=None,
        category_id=data["food_cat"].id,
        account_id=data["card"].id,
    )
    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.create_operation(payload)
    assert exc_info.value.code == "AMOUNT_MUST_BE_POSITIVE"


@pytest.mark.parametrize("bad_type", ["opening_balance", "transfer_in", "transfer_out"])
def test_create_operation_rejects_non_manual_types(services, bad_type: str) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]

    payload = OperationCreate.model_construct(
        operation_type=bad_type,
        amount=Decimal("100.00"),
        operation_date=date(2026, 2, 6),
        comment=None,
        category_id=data["food_cat"].id,
        account_id=data["card"].id,
    )
    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.create_operation(payload)
    assert exc_info.value.code == "OPERATION_TYPE_NOT_ALLOWED"


def test_create_operation_rejects_missing_or_archived_account(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]

    with pytest.raises(NotFoundError):
        op_svc.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 6),
                category_id=data["food_cat"].id,
                account_id=99999,
            )
        )

    acc_svc.archive_account(data["cash"].id)
    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 6),
                category_id=data["food_cat"].id,
                account_id=data["cash"].id,
            )
        )
    assert exc_info.value.code == "ACCOUNT_ARCHIVED"


def test_create_operation_rejects_invalid_or_mismatched_category(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    cat_svc: CategoryService = services["category_service"]

    # Wrong type (AT-14)
    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 6),
                category_id=data["salary_cat"].id,
                account_id=data["card"].id,
            )
        )
    assert exc_info.value.code == "CATEGORY_TYPE_MISMATCH"

    # Deactivated parent blocks subcategory
    cat_svc.deactivate_category(data["food_cat"].id)
    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 6),
                category_id=data["cafe_subcat"].id,
                account_id=data["card"].id,
            )
        )
    assert exc_info.value.code == "CATEGORY_INACTIVE"

    # Non-existent category
    with pytest.raises(NotFoundError):
        op_svc.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 2, 6),
                category_id=99999,
                account_id=data["card"].id,
            )
        )


def test_create_operation_warns_on_duplicate_without_blocking(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]

    first = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("450.00"),
            operation_date=date(2026, 2, 12),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    )
    assert first.duplicate_warning is None

    # Same account, type, amount, date -> warning, but still saved (even with different category)
    second = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount="400+50",
            operation_date=date(2026, 2, 12),
            category_id=data["cafe_subcat"].id,
            account_id=data["card"].id,
        )
    )
    assert second.duplicate_warning is not None
    assert second.duplicate_warning.matching_operation_ids == [first.operation.id]
    assert second.operation.id != first.operation.id

    # Different date -> no warning
    third = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("450.00"),
            operation_date=date(2026, 2, 13),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    )
    assert third.duplicate_warning is None


def test_get_and_list_operations_with_filters_and_sorting(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]

    op_old = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("100.00"),
            operation_date=date(2026, 2, 1),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    op_new = op_svc.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("500.00"),
            operation_date=date(2026, 2, 20),
            category_id=data["salary_cat"].id,
            account_id=data["cash"].id,
        )
    ).operation

    fetched = op_svc.get_operation(op_old.id)
    assert fetched.id == op_old.id
    assert fetched.account_name == "Основная карта"

    with pytest.raises(NotFoundError):
        op_svc.get_operation(99999)

    all_ops = op_svc.list_operations(None)
    # 2 opening_balance from _setup_basics + 2 created operations
    assert all_ops.total == 4
    assert all_ops.operations[0].id == op_new.id

    filtered = op_svc.list_operations(
        OperationFilter(
            date_from=date(2026, 2, 1),
            date_to=date(2026, 2, 15),
            account_id=data["card"].id,
            operation_type=OperationType.EXPENSE,
            category_id=data["food_cat"].id,
        )
    )
    assert filtered.total == 1
    assert [op.id for op in filtered.operations] == [op_old.id]

    with pytest.raises(BusinessRuleError) as exc_info:
        op_svc.list_operations(
            OperationFilter(date_from=date(2026, 2, 20), date_to=date(2026, 2, 1))
        )
    assert exc_info.value.code == "INVALID_DATE_RANGE"


def test_update_operation_updates_fields_balance_and_recalculates_old_and_new_budget(
    services,
) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    created = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("300.00"),
            operation_date=date(2026, 2, 10),
            comment="Обед",
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    budget_spy.calls.clear()

    # Update amount, date, category, account, and clear comment
    updated = op_svc.update_operation(
        created.id,
        OperationUpdate(
            amount="400+50",
            operation_date=date(2026, 3, 2),
            category_id=data["cafe_subcat"].id,
            account_id=data["cash"].id,
            comment="",
        ),
    )

    assert updated.amount == Decimal("450.00")
    assert updated.operation_date == date(2026, 3, 2)
    assert updated.category_id == data["cafe_subcat"].id
    assert updated.category_name == "Кафе"
    assert updated.account_id == data["cash"].id
    assert updated.account_name == "Наличные"
    assert updated.comment is None

    # Card restored to 10000, Cash reduced by 450 to 550
    assert acc_svc.get_balance(data["card"].id, date(2026, 3, 2)).balance == Decimal("10000.00")
    assert acc_svc.get_balance(data["cash"].id, date(2026, 3, 2)).balance == Decimal("550.00")

    # Both old (food_cat, 2026-02-10) and new (cafe_subcat, 2026-03-02) recalculated
    assert budget_spy.calls == [
        (data["food_cat"].id, date(2026, 2, 10)),
        (data["cafe_subcat"].id, date(2026, 3, 2)),
    ]


def test_update_operation_allows_comment_change_when_existing_category_deactivated(
    services,
) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    cat_svc: CategoryService = services["category_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    created = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("200.00"),
            operation_date=date(2026, 2, 10),
            comment="Старый комментарий",
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    cat_svc.deactivate_category(data["food_cat"].id)
    budget_spy.calls.clear()

    updated = op_svc.update_operation(created.id, OperationUpdate(comment="Новый комментарий"))
    assert updated.comment == "Новый комментарий"
    assert updated.category_id == data["food_cat"].id
    assert budget_spy.calls == []


def test_update_and_delete_reject_non_manual_operations(services) -> None:
    data = _setup_basics(services)
    db: Session = services["db"]
    op_svc: OperationService = services["operation_service"]

    # Find opening_balance operation created for card
    ops = op_svc.list_operations(
        OperationFilter(operation_type=OperationType.OPENING_BALANCE)
    ).operations
    opening_op = ops[0]

    with pytest.raises(BusinessRuleError) as exc_upd:
        op_svc.update_operation(opening_op.id, OperationUpdate(amount=Decimal("500.00")))
    assert exc_upd.value.code == "OPERATION_NOT_EDITABLE"

    with pytest.raises(BusinessRuleError) as exc_del:
        op_svc.delete_operation(opening_op.id)
    assert exc_del.value.code == "OPERATION_NOT_DELETABLE"

    # Also test transfer_out / transfer_in
    transfer = Transfer(comment="Перевод")
    db.add(transfer)
    db.flush()
    transfer_out = FinancialOperation(
        account_id=data["card"].id,
        transfer_id=transfer.id,
        operation_type=OperationType.TRANSFER_OUT.value,
        amount=Decimal("100.00"),
        operation_date=date(2026, 2, 15),
    )
    db.add(transfer_out)
    db.commit()

    with pytest.raises(BusinessRuleError) as exc_tr_upd:
        op_svc.update_operation(transfer_out.id, OperationUpdate(comment="x"))
    assert exc_tr_upd.value.code == "OPERATION_NOT_EDITABLE"

    with pytest.raises(BusinessRuleError) as exc_tr_del:
        op_svc.delete_operation(transfer_out.id)
    assert exc_tr_del.value.code == "OPERATION_NOT_DELETABLE"


def test_delete_operation_removes_record_updates_balance_and_recalculates_budget(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    created = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("700.00"),
            operation_date=date(2026, 2, 11),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    assert acc_svc.get_balance(data["card"].id, date(2026, 2, 11)).balance == Decimal("9300.00")
    budget_spy.calls.clear()

    op_svc.delete_operation(created.id)

    with pytest.raises(NotFoundError):
        op_svc.get_operation(created.id)
    assert acc_svc.get_balance(data["card"].id, date(2026, 2, 11)).balance == Decimal("10000.00")
    assert budget_spy.calls == [(data["food_cat"].id, date(2026, 2, 11))]

    with pytest.raises(NotFoundError):
        op_svc.delete_operation(99999)


def test_update_operation_deduplicates_budget_recalc_and_validates_targets(services) -> None:
    data = _setup_basics(services)
    op_svc: OperationService = services["operation_service"]
    acc_svc: AccountService = services["account_service"]
    cat_svc: CategoryService = services["category_service"]
    budget_spy: SpyBudgetService = services["budget_spy"]

    expense = op_svc.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("200.00"),
            operation_date=date(2026, 2, 10),
            category_id=data["food_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    income = op_svc.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("1000.00"),
            operation_date=date(2026, 2, 10),
            category_id=data["salary_cat"].id,
            account_id=data["card"].id,
        )
    ).operation
    budget_spy.calls.clear()

    # Same category & date, only amount changed -> single budget recalculation
    op_svc.update_operation(expense.id, OperationUpdate(amount=Decimal("250.00")))
    assert budget_spy.calls == [(data["food_cat"].id, date(2026, 2, 10))]
    budget_spy.calls.clear()

    # Updating income never triggers budget recalculation
    op_svc.update_operation(income.id, OperationUpdate(amount=Decimal("1200.00")))
    assert budget_spy.calls == []

    # Reject explicit None for non-nullable fields even if DTO validation bypassed
    null_amount_payload = OperationUpdate.model_construct(
        _fields_set={"amount"},
        amount=None,
    )
    with pytest.raises(BusinessRuleError) as exc_null:
        op_svc.update_operation(expense.id, null_amount_payload)
    assert exc_null.value.code == "VALIDATION_ERROR"

    # Reject changing to archived account
    acc_svc.archive_account(data["cash"].id)
    with pytest.raises(BusinessRuleError) as exc_acc:
        op_svc.update_operation(expense.id, OperationUpdate(account_id=data["cash"].id))
    assert exc_acc.value.code == "ACCOUNT_ARCHIVED"

    # Reject changing to wrong-type category
    with pytest.raises(BusinessRuleError) as exc_type:
        op_svc.update_operation(expense.id, OperationUpdate(category_id=data["salary_cat"].id))
    assert exc_type.value.code == "CATEGORY_TYPE_MISMATCH"

    # Reject changing to deactivated category
    cat_svc.deactivate_category(data["cafe_subcat"].id)
    with pytest.raises(BusinessRuleError) as exc_cat:
        op_svc.update_operation(expense.id, OperationUpdate(category_id=data["cafe_subcat"].id))
    assert exc_cat.value.code == "CATEGORY_INACTIVE"
