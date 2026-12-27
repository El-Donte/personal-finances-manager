from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.enums import AccountType, CategoryType
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.db.session import get_db
from app.main import app
from app.repositories.account_repo import AccountRepository
from app.repositories.budget_repo import BudgetRepository
from app.repositories.category_repo import CategoryRepository
from app.repositories.operation_repo import OperationRepository
from app.schemas.dto.account import AccountCreate
from app.schemas.dto.category import CategoryCreate, CategoryUpdate
from app.schemas.dto.operation import OperationCreate
from app.services.account_service import AccountService
from app.services.budget_service import BudgetService
from app.services.category_service import CategoryService
from app.services.operation_service import OperationService


class _Env:
    def __init__(self, db: Session) -> None:
        account_repo = AccountRepository(db)
        category_repo = CategoryRepository(db)
        operation_repo = OperationRepository(db)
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


def test_create_root_and_subcategory_inherits_parent_type(db_session: Session) -> None:
    env = _Env(db_session)

    with pytest.raises(BusinessRuleError) as req_exc:
        env.category_service.create_category(CategoryCreate(name="Без типа"))
    assert req_exc.value.code == "CATEGORY_TYPE_REQUIRED"

    parent = env.category_service.create_category(
        CategoryCreate(name="Еда", category_type=CategoryType.EXPENSE)
    )
    child = env.category_service.create_category(
        CategoryCreate(name="Кафе", parent_id=parent.id)
    )
    assert child.parent_id == parent.id
    assert child.category_type == CategoryType.EXPENSE
    assert child.is_effectively_active is True

    with pytest.raises(BusinessRuleError) as mismatch_exc:
        env.category_service.create_category(
            CategoryCreate(
                name="Смешанная",
                parent_id=parent.id,
                category_type=CategoryType.INCOME,
            )
        )
    assert mismatch_exc.value.code == "SUBCATEGORY_TYPE_MISMATCH"


def test_category_name_uniqueness_per_parent_and_active_only(db_session: Session) -> None:
    env = _Env(db_session)

    food = env.category_service.create_category(
        CategoryCreate(name="Food", category_type=CategoryType.EXPENSE)
    )
    other = env.category_service.create_category(
        CategoryCreate(name="Other", category_type=CategoryType.EXPENSE)
    )

    # Case-insensitive duplicate at root level rejected (Latin for SQLite compatibility)
    with pytest.raises(ConflictError) as dup_exc:
        env.category_service.create_category(
            CategoryCreate(name="food", category_type=CategoryType.EXPENSE)
        )
    assert dup_exc.value.code == "CATEGORY_NAME_DUPLICATE"

    # Same name under different parents is allowed
    c1 = env.category_service.create_category(CategoryCreate(name="Coffee", parent_id=food.id))
    c2 = env.category_service.create_category(CategoryCreate(name="Coffee", parent_id=other.id))
    assert c1.id != c2.id

    # Duplicate among active children of same parent rejected
    with pytest.raises(ConflictError):
        env.category_service.create_category(CategoryCreate(name="coffee", parent_id=food.id))

    # After deactivation, repository check frees the name for reuse.
    # (SQLite lacks postgresql_where on uq_categories_active_parent_lower_name,
    # so DB-level reuse of a deactivated name is verified against PostgreSQL.)
    env.category_service.deactivate_category(c1.id)
    assert env.category_service.repo.exists_active_with_name("Coffee", food.id) is False


def test_at04_rename_parent_preserves_historical_links(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    parent = env.category_service.create_category(
        CategoryCreate(name="Транспорт", category_type=CategoryType.EXPENSE)
    )
    child = env.category_service.create_category(
        CategoryCreate(name="Такси", parent_id=parent.id)
    )

    op = env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("450.00"),
            operation_date=date(2026, 12, 5),
            account_id=card.id,
            category_id=parent.id,
        )
    )

    renamed = env.category_service.rename_category(
        parent.id,
        CategoryUpdate(name="Поездки"),
    )
    assert renamed.id == parent.id
    assert renamed.name == "Поездки"
    assert env.operation_service.get_operation(op.operation.id).category_id == parent.id
    assert env.operation_service.get_operation(op.operation.id).category_name == "Поездки"
    assert env.category_service.get_category(child.id).parent_id == parent.id


def test_at05_deactivate_parent_blocks_subcategory_usage_and_tree(db_session: Session) -> None:
    env = _Env(db_session)
    card = env.account_service.create_account(
        AccountCreate(name="Карта", account_type=AccountType.BANK_CARD)
    )
    parent = env.category_service.create_category(
        CategoryCreate(name="Развлечения", category_type=CategoryType.EXPENSE)
    )
    child = env.category_service.create_category(
        CategoryCreate(name="Кино", parent_id=parent.id)
    )
    old_op = env.operation_service.create_operation(
        OperationCreate(
            operation_type="expense",
            amount=Decimal("600.00"),
            operation_date=date(2026, 12, 1),
            account_id=card.id,
            category_id=child.id,
        )
    )

    env.category_service.deactivate_category(parent.id)

    child_read = env.category_service.get_category(child.id)
    assert child_read.is_active is True
    assert child_read.is_effectively_active is False

    assert env.category_service.list_categories(only_active=True) == []
    assert len(env.category_service.list_categories(only_active=False)) == 2

    with pytest.raises(BusinessRuleError) as sub_exc:
        env.category_service.create_category(CategoryCreate(name="Театр", parent_id=parent.id))
    assert sub_exc.value.code == "PARENT_CATEGORY_INACTIVE"

    with pytest.raises(BusinessRuleError) as op_exc:
        env.operation_service.create_operation(
            OperationCreate(
                operation_type="expense",
                amount=Decimal("300.00"),
                operation_date=date(2026, 12, 2),
                account_id=card.id,
                category_id=child.id,
            )
        )
    assert op_exc.value.code == "CATEGORY_INACTIVE"

    # Historical operation still links to child
    assert env.operation_service.get_operation(old_op.operation.id).category_id == child.id

    with pytest.raises(NotFoundError) as nf_exc:
        env.category_service.get_category(999999)
    assert nf_exc.value.code == "CATEGORY_NOT_FOUND"


def test_categories_api_tree_rename_deactivate_and_no_delete(client: TestClient) -> None:
    parent_resp = client.post(
        "/api/v1/categories",
        json={"name": "Дом", "category_type": "expense"},
    )
    assert parent_resp.status_code == 201
    parent_id = parent_resp.json()["id"]

    child_resp = client.post(
        "/api/v1/categories",
        json={"name": "Коммуналка", "parent_id": parent_id},
    )
    assert child_resp.status_code == 201
    assert child_resp.json()["category_type"] == "expense"

    tree_resp = client.get("/api/v1/categories/tree", params={"category_type": "expense"})
    assert tree_resp.status_code == 200
    tree = tree_resp.json()
    assert len(tree) == 1
    assert len(tree[0]["children"]) == 1

    # Physical DELETE is not available (AT-05)
    delete_resp = client.delete(f"/api/v1/categories/{parent_id}")
    assert delete_resp.status_code == 405

    deact_resp = client.post(f"/api/v1/categories/{parent_id}/deactivate")
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False

    assert client.get("/api/v1/categories", params={"only_active": True}).json() == []
