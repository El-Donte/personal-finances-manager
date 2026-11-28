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
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import OperationType

if TYPE_CHECKING:
    from app.models.account import Account
    from app.models.category import Category
    from app.models.import_data import ImportRow
    from app.models.transfer import Transfer


class FinancialOperation(Base):
    __tablename__ = "financial_operations"
    __table_args__ = (
        CheckConstraint(
            f"operation_type IN ({', '.join(repr(t.value) for t in OperationType)})",
            name="valid_operation_type",
        ),
        CheckConstraint(
            "(operation_type = 'opening_balance' AND amount >= 0) "
            "OR (operation_type <> 'opening_balance' AND amount > 0)",
            name="valid_amount_by_type",
        ),
        CheckConstraint(
            "(operation_type IN ('income', 'expense') AND category_id IS NOT NULL AND transfer_id IS NULL) "
            "OR (operation_type IN ('transfer_in', 'transfer_out') AND transfer_id IS NOT NULL AND category_id IS NULL) "
            "OR (operation_type = 'opening_balance' AND transfer_id IS NULL AND category_id IS NULL)",
            name="valid_links_by_operation_type",
        ),
        Index("ix_fin_ops_account_date", "account_id", "operation_date"),
        Index("ix_fin_ops_category_date", "category_id", "operation_date"),
        Index("ix_fin_ops_date_type", "operation_date", "operation_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    transfer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transfers.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True
    )
    operation_type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    operation_date: Mapped[date] = mapped_column(Date, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    account: Mapped[Account] = relationship(back_populates="operations")
    transfer: Mapped[Transfer | None] = relationship(back_populates="operations")
    category: Mapped[Category | None] = relationship(back_populates="operations")
    import_row: Mapped[ImportRow | None] = relationship(
        back_populates="financial_operation", uselist=False
    )