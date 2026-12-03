from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.models import Category
from app.core.enums import CategoryType


class CategoryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, category_id: int) -> Category | None:
        return self.db.get(Category, category_id)

    def list_all(self, category_type: CategoryType | None) -> list[Category]:
        stmt = select(Category)

        if category_type is not None:
            stmt = stmt.where(Category.category_type == category_type.value)

        stmt = stmt.order_by(Category.name.asc(), Category.id.asc())
        return list(self.db.scalars(stmt).all())

    def add(self, category: Category) -> Category:
        self.db.add(category)
        return category

    def exists_active_with_name(
            self,
            name: str,
            parent_id:int | None,
            exclude_id:int | None = None
    ) -> bool:
        stmt = (
            select(Category.id)
            .where(
                func.lower(Category.name) == name.lower(),
                Category.is_active.is_(True)
            )
        )

        if parent_id is None:
            stmt = stmt.where(Category.parent_category_id.is_(None))
        else:
            stmt = stmt.where(Category.parent_category_id == parent_id)

        if exclude_id is not None:
            stmt = stmt.where(Category.id != exclude_id)

        result = self.db.execute(stmt.limit(1))
        return result.scalar_one_or_none() is not None