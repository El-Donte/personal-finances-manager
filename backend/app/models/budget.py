from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import CategoryType, PeriodType

if TYPE_CHECKING:
    from app.models.category import Category


class BudgetPeriod(Base):
    __tablename__ = "budget_periods"
    __table_args__ = (
        CheckConstraint(
            f"period_type IN ({', '.join(repr(t.value) for t in PeriodType)})",
            name="valid_period_type",
        ),
        CheckConstraint("date_to >= date_from", name="valid_date_range"),
        UniqueConstraint("period_type", "date_from", "date_to", name="uq_budget_period_bounds"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    period_type: Mapped[str] = mapped_column(String(10), nullable=False)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    plans: Mapped[list[BudgetPlan]] = relationship(
        back_populates="period", cascade="all, delete-orphan"
    )
    facts: Mapped[list[BudgetFact]] = relationship(
        back_populates="period", cascade="all, delete-orphan"
    )


class BudgetPlan(Base):
    __tablename__ = "budget_plans"
    __table_args__ = (
        CheckConstraint(
            f"plan_type IN ({', '.join(repr(t.value) for t in CategoryType)})",
            name="valid_plan_type",
        ),
        CheckConstraint("planned_amount > 0", name="planned_amount_positive"),
        UniqueConstraint("period_id", "category_id", name="uq_budget_plan_period_category"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    period_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("budget_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_type: Mapped[str] = mapped_column(String(10), nullable=False)
    planned_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    period: Mapped[BudgetPeriod] = relationship(back_populates="plans")
    category: Mapped[Category] = relationship(back_populates="budget_plans")
    fact: Mapped[BudgetFact | None] = relationship(back_populates="plan", uselist=False)


class BudgetFact(Base):
    __tablename__ = "budget_facts"
    __table_args__ = (
        CheckConstraint("actual_amount >= 0", name="actual_amount_non_negative"),
        UniqueConstraint("period_id", "category_id", name="uq_budget_fact_period_category"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    period_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("budget_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("budget_plans.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    actual_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )
    variance_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    execution_percent: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    period: Mapped[BudgetPeriod] = relationship(back_populates="facts")
    category: Mapped[Category] = relationship(back_populates="budget_facts")
    plan: Mapped[BudgetPlan | None] = relationship(back_populates="fact")