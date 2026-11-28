from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import CategoryType

if TYPE_CHECKING:
    from app.models.budget import BudgetFact, BudgetPlan
    from app.models.operation import FinancialOperation


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint(
            f"category_type IN ({', '.join(repr(t.value) for t in CategoryType)})",
            name="valid_category_type",
        ),
        CheckConstraint("parent_category_id IS DISTINCT FROM id", name="no_self_parent"),
        # FR-CAT-06: уникальность имени без учёта регистра среди активных категорий одного родителя
        Index(
            "uq_categories_active_parent_lower_name",
            text("COALESCE(parent_category_id, 0)"),
            text("LOWER(name)"),
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    parent_category_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category_type: Mapped[str] = mapped_column(String(10), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    parent: Mapped[Category | None] = relationship(
        remote_side="Category.id", back_populates="children"
    )
    children: Mapped[list[Category]] = relationship(back_populates="parent")
    operations: Mapped[list[FinancialOperation]] = relationship(back_populates="category")
    budget_plans: Mapped[list[BudgetPlan]] = relationship(back_populates="category")
    budget_facts: Mapped[list[BudgetFact]] = relationship(back_populates="category")