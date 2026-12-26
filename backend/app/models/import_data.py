from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.core.enums import ImportBatchStatus, ImportRowStatus

if TYPE_CHECKING:
    from app.models.operation import FinancialOperation


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        CheckConstraint(
            f"import_status IN ({', '.join(repr(s.value) for s in ImportBatchStatus)})",
            name="valid_import_batch_status",
        ),
        CheckConstraint("file_format = 'csv'", name="valid_file_format"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(
        String(10), nullable=False, default="csv", server_default=text("'csv'")
    )
    encoding: Mapped[str | None] = mapped_column(String(20), nullable=True)
    delimiter: Mapped[str | None] = mapped_column(String(5), nullable=True)
    column_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    import_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ImportBatchStatus.UPLOADED.value
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    rows: Mapped[list[ImportRow]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class ImportRow(Base):
    __tablename__ = "import_rows"
    __table_args__ = (
        CheckConstraint("row_number > 0", name="row_number_positive"),
        CheckConstraint(
            f"row_status IN ({', '.join(repr(s.value) for s in ImportRowStatus)})",
            name="valid_import_row_status",
        ),
        UniqueConstraint("import_batch_id", "row_number", name="uq_import_row_batch_number"),
        Index("ix_import_rows_batch_status", "import_batch_id", "row_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    import_batch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    parsed_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    parsed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    parsed_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parsed_account_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parsed_category_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    duplicate_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    row_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ImportRowStatus.PENDING.value
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    financial_operation_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("financial_operations.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )

    batch: Mapped[ImportBatch] = relationship(back_populates="rows")
    financial_operation: Mapped[FinancialOperation | None] = relationship(
        back_populates="import_row"
    )