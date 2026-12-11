from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.enums import CategoryType
from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    ErrorDetailItem,
    NotFoundError,
)
from app.models import Category
from app.repositories.category_repo import CategoryRepository
from app.schemas.dto.category import (
    CategoryCreate,
    CategoryRead,
    CategoryTreeNode,
    CategoryUpdate,
)

_UQ_ACTIVE_CATEGORY_NAME = "uq_categories_active_parent_lower_name"


class CategoryService:
    def __init__(self, db: Session, repo: CategoryRepository) -> None:
        self.db = db
        self.repo = repo

    def _get_existing_category(self, category_id: int) -> Category:
        category = self.repo.get_by_id(category_id)
        if category is None:
            raise NotFoundError(
                code="CATEGORY_NOT_FOUND",
                message=f"Категория с идентификатором {category_id} не найдена.",
            )
        return category

    @staticmethod
    def _to_read(self, category: Category, is_effectively_active: bool) -> CategoryRead:
        return CategoryRead(
            id=category.id,
            parent_id=category.parent_category_id,
            name=category.name,
            category_type=CategoryType(category.category_type),
            is_active=category.is_active,
            is_effectively_active=is_effectively_active,
            created_at=category.created_at,
        )

    @staticmethod
    def _raise_duplicate_name(name: str) -> None:
        raise ConflictError(
            code="CATEGORY_NAME_DUPLICATE",
            message=(
                f"Активная категория с названием «{name}» "
                "уже существует на этом уровне."
            ),
            details=[ErrorDetailItem(field="name", message="Укажите уникальное название.")],
        )

    @staticmethod
    def _is_duplicate_name_integrity_error(exc: IntegrityError) -> bool:
        diag = getattr(exc.orig, "diag", None)
        constraint_name = getattr(diag, "constraint_name", None)
        if constraint_name == _UQ_ACTIVE_CATEGORY_NAME:
            return True
        return _UQ_ACTIVE_CATEGORY_NAME in str(exc)

    def _commit_and_refresh(
        self,
        category: Category,
        duplicate_name: str | None = None,
    ) -> Category:
        try:
            self.db.commit()
            self.db.refresh(category)
        except IntegrityError as exc:
            self.db.rollback()
            if duplicate_name is not None and self._is_duplicate_name_integrity_error(exc):
                self._raise_duplicate_name(duplicate_name)
            raise
        except Exception:
            self.db.rollback()
            raise
        return category

    @staticmethod
    def _compute_effective_active_map(categories: list[Category]) -> dict[int, bool]:
        by_id = {cat.id: cat for cat in categories}
        memo: dict[int, bool] = {}

        def resolve(cat_id: int, visits: set[int]) -> bool:
            if cat_id in memo:
                return memo[cat_id]
            cat = by_id[cat_id]
            if not cat.is_active:
                memo[cat_id] = False
                return False
            if cat.parent_category_id is None or cat.parent_category_id not in by_id:
                memo[cat_id] = True
                return True
            if cat.parent_category_id in visits:
                memo[cat_id] = False
                return False

            visits.add(cat_id)
            try:
                res = resolve(cat.parent_category_id, visits)
            finally:
                visits.remove(cat_id)
            memo[cat_id] = res
            return res

        visiting: set[int] = set()
        for cat in categories:
            resolve(cat.id, visiting)
        return memo

    def _is_chain_active(self, category: Category) -> bool:
        current: Category | None = category
        visited: set[int] = set()

        while current is not None:
            if not current.is_active:
                return False
            if current.id in visited:
                break
            visited.add(current.id)
            current = (
                self.repo.get_by_id(current.parent_category_id)
                if current.parent_category_id is not None
                else None
            )

        return True

    def _ensure_chain_is_active(
        self,
        category: Category,
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        if not self._is_chain_active(category):
            raise BusinessRuleError(
                code="CATEGORY_INACTIVE",
                message=(
                    f"Категория «{category.name}» (или её родительская категория) деактивирована."
                ),
                details=details,
            )

    def ensure_usable_category(self, category_id: int, expected_type: CategoryType) -> Category:
        category = self._get_existing_category(category_id)
        self._ensure_chain_is_active(
            category,
            details=[ErrorDetailItem(field="category_id", message="Выберите активную категорию.")],
        )

        if category.category_type != expected_type.value:
            expected_label = "Доход" if expected_type == CategoryType.INCOME else "Расход"
            raise BusinessRuleError(
                code="CATEGORY_TYPE_MISMATCH",
                message=(
                    f"Тип категории не совпадает с типом операции (требуется «{expected_label}»)."
                ),
                details=[
                    ErrorDetailItem(
                        field="category_id",
                        message=f"Выберите категорию с типом «{expected_label}».",
                    )
                ],
            )
        return category

    def list_categories(
        self,
        category_type: CategoryType | None = None,
        only_active: bool = False,
    ) -> list[CategoryRead]:
        categories = self.repo.list_all(category_type=category_type)
        effective_map = self._compute_effective_active_map(categories)

        result = [self._to_read(cat, effective_map[cat.id]) for cat in categories]
        if only_active:
            result = [item for item in result if item.is_effectively_active]
        return result

    def get_category_tree(
        self,
        category_type: CategoryType | None = None,
        only_active: bool = False,
    ) -> list[CategoryTreeNode]:
        items = self.list_categories(category_type=category_type, only_active=only_active)
        nodes = {item.id: CategoryTreeNode.model_validate(item) for item in items}

        roots: list[CategoryTreeNode] = []
        for node in nodes.values():
            if node.parent_id is not None and node.parent_id in nodes:
                nodes[node.parent_id].children.append(node)
            else:
                roots.append(node)
        return roots

    def get_category(self, category_id: int) -> CategoryRead:
        category = self._get_existing_category(category_id)
        return self._to_read(category, self._is_chain_active(category))

    def create_category(self, data: CategoryCreate) -> CategoryRead:
        resolved_type: CategoryType

        if data.parent_id is not None:
            parent = self._get_existing_category(data.parent_id)
            if not self._is_chain_active(parent):
                raise BusinessRuleError(
                    code="PARENT_CATEGORY_INACTIVE",
                    message="Нельзя создать подкатегорию внутри деактивированной категории.",
                    details=[
                        ErrorDetailItem(
                            field="parent_id",
                            message="Выберите активную родительскую категорию.",
                        )
                    ],
                )
            parent_type = CategoryType(parent.category_type)
            if data.category_type is not None and data.category_type != parent_type:
                raise BusinessRuleError(
                    code="SUBCATEGORY_TYPE_MISMATCH",
                    message="Подкатегория должна иметь тот же тип, что и родительская категория.",
                    details=[
                        ErrorDetailItem(
                            field="category_type",
                            message=(
                                "Укажите тип, совпадающий с родительской категорией, "
                                "или не передавайте его."
                            ),
                        )
                    ],
                )
            resolved_type = parent_type
        else:
            if data.category_type is None:
                raise BusinessRuleError(
                    code="CATEGORY_TYPE_REQUIRED",
                    message=(
                        "Для корневой категории необходимо указать тип («income» или «expense»)."
                    ),
                    details=[ErrorDetailItem(field="category_type", message="Обязательное поле.")],
                )
            resolved_type = data.category_type

        if self.repo.exists_active_with_name(data.name, data.parent_id):
            self._raise_duplicate_name(data.name)

        category = Category(
            parent_category_id=data.parent_id,
            name=data.name,
            category_type=resolved_type.value,
            is_active=True,
        )
        self.repo.add(category)
        category = self._commit_and_refresh(category, duplicate_name=data.name)
        return self._to_read(category, is_effectively_active=True)

    def rename_category(self, category_id: int, data: CategoryUpdate) -> CategoryRead:
        category = self._get_existing_category(category_id)
        self._ensure_chain_is_active(category)

        if self.repo.exists_active_with_name(
            data.name,
            category.parent_category_id,
            exclude_id=category.id,
        ):
            self._raise_duplicate_name(data.name)

        category.name = data.name
        category = self._commit_and_refresh(category, duplicate_name=data.name)
        return self._to_read(category, is_effectively_active=True)

    def deactivate_category(self, category_id: int) -> CategoryRead:
        category = self._get_existing_category(category_id)
        if category.is_active:
            category.is_active = False
            category = self._commit_and_refresh(category)
        return self._to_read(category, is_effectively_active=False)
