from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType, DynamicsGranularity, PeriodType
from app.core.exceptions import BusinessRuleError
from app.repositories.account_repo import AccountRepository
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.repositories.transfer_repo import TransferRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.analytics import AnalyticsFilter, DashboardFilter, DynamicsFilter
from app.schemas.dto.budget import BudgetPeriodCreate, BudgetPlanUpsert
from app.schemas.dto.category import CategoryCreate
from app.schemas.dto.operation import OperationCreate, OperationUpdate
from app.schemas.dto.transfer import TransferCreate
from app.services.account_service import AccountService
from app.services.analytics_service import AnalyticsService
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
        analytics_repo = AnalyticsRepository(db)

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
        self.analytics_service = AnalyticsService(
            repo=analytics_repo,
            account_service=self.account_service,
            budget_service=self.budget_service,
            operation_service=self.operation_service,
        )


def _seed_basic_data(env: _Env) -> dict[str, int]:
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    cash = env.account_service.create_account(
        AccountCreate(
            name="Наличные",
            account_type=AccountType.CASH,
            opening_balance=Decimal("2000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    bonus = env.category_service.create_category(
        CategoryCreate(name="Премия", category_type=CategoryType.INCOME)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    transport = env.category_service.create_category(
        CategoryCreate(name="Транспорт", category_type=CategoryType.EXPENSE)
    )

    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("60000.00"),
            operation_date=date(2026, 12, 2),
            account_id=card.id,
            category_id=salary.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("20000.00"),
            operation_date=date(2026, 12, 5),
            account_id=cash.id,
            category_id=bonus.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("3000.00"),
            operation_date=date(2026, 12, 3),
            account_id=card.id,
            category_id=food.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("1000.00"),
            operation_date=date(2026, 12, 3),
            account_id=cash.id,
            category_id=transport.id,
        )
    )
    env.transfer_service.create_transfer(
        TransferCreate(
            source_account_id=card.id,
            target_account_id=cash.id,
            amount=Decimal("5000.00"),
            operation_date=date(2026, 12, 4),
            comment="Снятие наличных",
        )
    )

    return {
        "card_id": card.id,
        "cash_id": cash.id,
        "salary_id": salary.id,
        "bonus_id": bonus.id,
        "food_id": food.id,
        "transport_id": transport.id,
    }


def test_at11_summary_by_category_and_dynamics_exclude_transfers_and_opening(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    _seed_basic_data(env)

    filters = AnalyticsFilter(
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 31),
    )

    summary = env.analytics_service.get_summary(filters)
    assert summary.income == Decimal("80000.00")
    assert summary.expense == Decimal("4000.00")
    assert summary.net_amount == Decimal("76000.00")
    assert summary.has_data is True
    assert isinstance(summary.income, Decimal)
    assert isinstance(summary.expense, Decimal)
    assert isinstance(summary.net_amount, Decimal)

    by_cat = env.analytics_service.get_by_category(filters)
    assert by_cat.total_income == Decimal("80000.00")
    assert by_cat.total_expense == Decimal("4000.00")
    assert [(i.category_name, i.amount, i.share_percent) for i in by_cat.income] == [
        ("Зарплата", Decimal("60000.00"), Decimal("75.00")),
        ("Премия", Decimal("20000.00"), Decimal("25.00")),
    ]
    assert [(i.category_name, i.amount, i.share_percent) for i in by_cat.expense] == [
        ("Еда", Decimal("3000.00"), Decimal("75.00")),
        ("Транспорт", Decimal("1000.00"), Decimal("25.00")),
    ]

    dynamics = env.analytics_service.get_dynamics(
        DynamicsFilter(
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
            granularity=DynamicsGranularity.DAY,
        )
    )
    assert dynamics.total_income == Decimal("80000.00")
    assert dynamics.total_expense == Decimal("4000.00")
    assert dynamics.net_amount == Decimal("76000.00")
    # 2026-12-01 (opening_balance) and 2026-12-04 (transfer) must not appear
    assert [
        (p.period_start, p.income, p.expense, p.net_amount) for p in dynamics.points
    ] == [
        (date(2026, 12, 2), Decimal("60000.00"), Decimal("0.00"), Decimal("60000.00")),
        (date(2026, 12, 3), Decimal("0.00"), Decimal("4000.00"), Decimal("-4000.00")),
        (date(2026, 12, 5), Decimal("20000.00"), Decimal("0.00"), Decimal("20000.00")),
    ]


def test_empty_period_returns_zeros_and_empty_lists(db_session: Session) -> None:
    env = _Env(db_session)
    _seed_basic_data(env)

    filters = AnalyticsFilter(
        date_from=date(2025, 1, 1),
        date_to=date(2025, 1, 31),
    )

    summary = env.analytics_service.get_summary(filters)
    assert summary.income == Decimal("0.00")
    assert summary.expense == Decimal("0.00")
    assert summary.net_amount == Decimal("0.00")
    assert summary.has_data is False

    by_cat = env.analytics_service.get_by_category(filters)
    assert by_cat.total_income == Decimal("0.00")
    assert by_cat.total_expense == Decimal("0.00")
    assert by_cat.income == []
    assert by_cat.expense == []

    dynamics = env.analytics_service.get_dynamics(
        DynamicsFilter(
            date_from=date(2025, 1, 1),
            date_to=date(2025, 1, 31),
            granularity=DynamicsGranularity.MONTH,
        )
    )
    assert dynamics.total_income == Decimal("0.00")
    assert dynamics.total_expense == Decimal("0.00")
    assert dynamics.net_amount == Decimal("0.00")
    assert dynamics.points == []


def test_only_expenses_leaves_income_empty_and_rounds_shares(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    cat_a = env.category_service.create_category(
        CategoryCreate(name="бета", category_type=CategoryType.EXPENSE)
    )
    cat_b = env.category_service.create_category(
        CategoryCreate(name="Альфа", category_type=CategoryType.EXPENSE)
    )
    cat_c = env.category_service.create_category(
        CategoryCreate(name="гамма", category_type=CategoryType.EXPENSE)
    )
    for cat in (cat_a, cat_b, cat_c):
        env.operation_service.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("100.00"),
                operation_date=date(2026, 12, 10),
                account_id=card.id,
                category_id=cat.id,
            )
        )

    by_cat = env.analytics_service.get_by_category(AnalyticsFilter())
    assert by_cat.total_income == Decimal("0.00")
    assert by_cat.income == []
    assert by_cat.total_expense == Decimal("300.00")
    # Case-insensitive tie-breaking sort by category name
    assert [(i.category_name, i.share_percent) for i in by_cat.expense] == [
        ("Альфа", Decimal("33.33")),
        ("бета", Decimal("33.33")),
        ("гамма", Decimal("33.33")),
    ]


def test_account_filter_preserves_archived_history_and_deduplicates_without_mutation(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    ids = _seed_basic_data(env)
    env.account_service.archive_account(ids["cash_id"])

    raw_filters = AnalyticsFilter.model_construct(
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 31),
        account_ids=[ids["cash_id"], ids["cash_id"]],
    )

    summary = env.analytics_service.get_summary(raw_filters)
    assert summary.income == Decimal("20000.00")
    assert summary.expense == Decimal("1000.00")
    assert summary.net_amount == Decimal("19000.00")
    assert summary.account_ids == [ids["cash_id"]]
    # Input DTO was not mutated
    assert raw_filters.account_ids == [ids["cash_id"], ids["cash_id"]]


def test_deactivated_category_remains_in_by_category(db_session: Session) -> None:
    env = _Env(db_session)
    ids = _seed_basic_data(env)
    env.category_service.deactivate_category(ids["food_id"])

    by_cat = env.analytics_service.get_by_category(AnalyticsFilter())
    names = [item.category_name for item in by_cat.expense]
    assert "Еда" in names


def test_invalid_account_ids_and_date_range_raise_business_errors(
    db_session: Session,
) -> None:
    env = _Env(db_session)

    invalid_id_filter = AnalyticsFilter.model_construct(
        date_from=None,
        date_to=None,
        account_ids=[1, 1, -5],
    )
    with pytest.raises(BusinessRuleError) as exc_info:
        env.analytics_service.get_summary(invalid_id_filter)
    assert exc_info.value.code == "INVALID_ACCOUNT_ID"

    with pytest.raises(BusinessRuleError) as date_exc:
        env.analytics_service.get_summary(
            AnalyticsFilter(
                date_from=date(2026, 12, 10),
                date_to=date(2026, 12, 1),
            )
        )
    assert date_exc.value.code == "INVALID_DATE_RANGE"


def test_dynamics_week_and_month_boundaries(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )

    # 2026-12-28 is Monday; 2027-01-03 is Sunday (same week, crosses year boundary)
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("200.00"),
            operation_date=date(2026, 12, 28),
            account_id=card.id,
            category_id=food.id,
        )
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("1000.00"),
            operation_date=date(2027, 1, 3),
            account_id=card.id,
            category_id=salary.id,
        )
    )
    # February 2028 (leap year -> 29 days)
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("500.00"),
            operation_date=date(2028, 2, 15),
            account_id=card.id,
            category_id=food.id,
        )
    )

    weekly = env.analytics_service.get_dynamics(
        DynamicsFilter(
            date_from=date(2026, 12, 1),
            date_to=date(2027, 1, 31),
            granularity=DynamicsGranularity.WEEK,
        )
    )
    assert len(weekly.points) == 1
    assert weekly.points[0].period_start == date(2026, 12, 28)
    assert weekly.points[0].period_end == date(2027, 1, 3)
    assert weekly.points[0].income == Decimal("1000.00")
    assert weekly.points[0].expense == Decimal("200.00")
    assert weekly.points[0].net_amount == Decimal("800.00")

    monthly = env.analytics_service.get_dynamics(
        DynamicsFilter(granularity=DynamicsGranularity.MONTH)
    )
    assert [
        (p.period_start, p.period_end, p.income, p.expense) for p in monthly.points
    ] == [
        (date(2026, 12, 1), date(2026, 12, 31), Decimal("0.00"), Decimal("200.00")),
        (date(2027, 1, 1), date(2027, 1, 31), Decimal("1000.00"), Decimal("0.00")),
        (date(2028, 2, 1), date(2028, 2, 29), Decimal("0.00"), Decimal("500.00")),
    ]


def test_at12_update_and_delete_operation_recalculate_analytics(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    created = env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("500.00"),
            operation_date=date(2026, 12, 10),
            account_id=card.id,
            category_id=food.id,
        )
    )

    assert env.analytics_service.get_summary(AnalyticsFilter()).expense == Decimal("500.00")

    env.operation_service.update_operation(
        created.operation.id,
        OperationUpdate(amount=Decimal("750.00")),
    )
    assert env.analytics_service.get_summary(AnalyticsFilter()).expense == Decimal("750.00")

    env.operation_service.delete_operation(created.operation.id)
    summary = env.analytics_service.get_summary(AnalyticsFilter())
    assert summary.expense == Decimal("0.00")
    assert summary.has_data is False


def test_dashboard_aggregates_active_accounts_budget_priority_and_recent_ops(
    db_session: Session,
) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(
            name="Карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("10000.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    archived = env.account_service.create_account(
        AccountCreate(
            name="Старая карта",
            account_type=AccountType.BANK_CARD,
            opening_balance=Decimal("99999.00"),
            opening_balance_date=date(2026, 12, 1),
        )
    )
    env.account_service.archive_account(archived.id)

    food = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    salary = env.category_service.create_category(
        CategoryCreate(name="Зарплата", category_type=CategoryType.INCOME)
    )
    env.operation_service.create_operation(
        OperationCreate(
            operation_type="income",
            amount=Decimal("5000.00"),
            operation_date=date(2026, 12, 5),
            account_id=card.id,
            category_id=salary.id,
        )
    )
    for day in (6, 7, 8):
        env.operation_service.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("400.00"),
                operation_date=date(2026, 12, day),
                account_id=card.id,
                category_id=food.id,
            )
        )

    # Create year, week, and month budgets covering 2026-12-10
    year_period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.YEAR,
            date_from=date(2026, 1, 1),
            date_to=date(2026, 12, 31),
        )
    )
    week_period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.WEEK,
            date_from=date(2026, 12, 7),
            date_to=date(2026, 12, 13),
        )
    )
    month_period = env.budget_service.create_period(
        BudgetPeriodCreate(
            period_type=PeriodType.MONTH,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
        )
    )
    env.budget_service.upsert_plan(
        month_period.id,
        BudgetPlanUpsert(category_id=food.id, planned_amount=Decimal("2000.00")),
    )
    assert year_period.id != month_period.id
    assert week_period.id != month_period.id

    dashboard = env.analytics_service.get_dashboard(
        DashboardFilter(
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
            as_of_date=date(2026, 12, 10),
            recent_limit=2,
        )
    )
    assert dashboard.summary.income == Decimal("5000.00")
    assert dashboard.summary.expense == Decimal("1200.00")
    assert [acc.id for acc in dashboard.accounts] == [card.id]
    assert dashboard.total_balance == Decimal("13800.00")
    assert dashboard.current_budget is not None
    assert dashboard.current_budget.period.id == month_period.id
    assert dashboard.current_budget.total_planned == Decimal("2000.00")
    assert dashboard.current_budget.total_actual == Decimal("1200.00")
    assert len(dashboard.recent_operations) == 2
    assert dashboard.recent_operations[0].operation_date == date(2026, 12, 8)
    assert dashboard.recent_operations[1].operation_date == date(2026, 12, 7)

    # No budget covers 2024-05-01 -> current_budget is None
    empty_budget_dashboard = env.analytics_service.get_dashboard(
        DashboardFilter(as_of_date=date(2024, 5, 1))
    )
    assert empty_budget_dashboard.current_budget is None
    assert empty_budget_dashboard.total_balance == Decimal("0.00")
