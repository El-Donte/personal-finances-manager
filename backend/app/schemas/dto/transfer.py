from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.utils import normalize_amount_input, normalize_comment
from app.schemas.dto.operation import OperationRead


class TransferCreate(BaseModel):
    source_account_id: int = Field(..., gt=0, description='id счета отправления')
    target_account_id: int = Field(..., gt=0, description='id счета назначения')
    amount: Decimal = Field(
        ...,
        gt=Decimal("0.00"),
        max_digits=14,
        decimal_places=2,
        description="Сумма перевода",
    )
    operation_date: date = Field(..., description="Дата операции")
    comment: str | None = Field(default=None, max_length=2000, description="Комментарий к переводу")

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        return normalize_amount_input(v)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: str | None) -> str | None:
        return normalize_comment(v)

    @model_validator(mode="after")
    def validate_account_ids(self) -> Self:
        if self.target_account_id == self.source_account_id:
            raise ValueError("Счет назначения и отправления не может быть одним и тем же")
        return self

class TransferUpdate(BaseModel):
    source_account_id: int | None = Field(default=None, gt=0, description='id счета отправления')
    target_account_id: int | None = Field(default=None, gt=0, description='id счета назначения')
    amount: Decimal | None = Field(
        default=None,
        gt=Decimal("0.00"),
        max_digits=14,
        decimal_places=2,
        description="Сумма перевода",
    )
    operation_date: date | None = Field(default=None, description="Дата операции")
    comment: str | None = Field(default=None, max_length=2000, description="Комментарий к переводу")

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        if v is None:
            return None
        return normalize_amount_input(v)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: str | None) -> str | None:
        return normalize_comment(v)

    @model_validator(mode="after")
    def validate_update_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Необходимо передать хотя бы одно поле для обновления.")
        for field_name in ("amount", "operation_date", "source_account_id", "target_account_id"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"Поле «{field_name}» не может быть пустым.")
        return self

    @model_validator(mode="after")
    def validate_account_ids(self) -> Self:
        if ((self.target_account_id == self.source_account_id)
                and (self.target_account_id is not None or self.source_account_id is not None)):
            raise ValueError("Счет назначения и отправления не может быть одним и тем же")
        return self

class TransferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source_account_id: int
    target_account_id: int
    source_account_name: str
    target_account_name: str
    amount: Decimal
    comment: str | None
    operation_date: date
    operations: list[OperationRead]
    created_at: datetime
