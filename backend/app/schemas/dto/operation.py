from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import OperationType
from app.core.utils import normalize_amount_input, normalize_comment

ManualOperationType = Literal["income", "expense"]


class OperationCreate(BaseModel):
    operation_type: ManualOperationType = Field(
        ..., description="Тип обычной операции: income или expense"
    )
    amount: str | Decimal = Field(
        ...,
        description="Положительная сумма или арифметическое выражение (например, '350+120+90')",
    )
    operation_date: date = Field(..., description="Дата операции")
    comment: str | None = Field(default=None, max_length=2000, description="Комментарий")
    category_id: int = Field(
        ..., gt=0, description="ID активной категории соответствующего типа"
    )
    account_id: int = Field(..., gt=0, description="ID активного счёта")

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        return normalize_amount_input(v, allow_expression=True)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: str | None) -> str | None:
        return normalize_comment(v)


class OperationUpdate(BaseModel):
    amount: str | Decimal | None = Field(
        default=None,
        description="Положительная сумма или арифметическое выражение (например, '350+120+90')",
    )
    operation_date: date | None = Field(default=None, description="Дата операции")
    comment: str | None = Field(default=None, max_length=2000, description="Комментарий")
    category_id: int | None = Field(
        default=None, gt=0, description="ID активной категории соответствующего типа"
    )
    account_id: int | None = Field(default=None, gt=0, description="ID активного счёта")

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_type(cls, v: object) -> object:
        if v is None:
            return None
        return normalize_amount_input(v, allow_expression=True)

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, v: str | None) -> str | None:
        return normalize_comment(v)

    @model_validator(mode="after")
    def validate_update_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Необходимо передать хотя бы одно поле для обновления.")
        for field_name in ("amount", "operation_date", "category_id", "account_id"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"Поле «{field_name}» не может быть пустым.")
        return self


class OperationFilter(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    category_id: int | None = Field(default=None, gt=0)
    account_id: int | None = Field(default=None, gt=0)
    operation_type: OperationType | None = None
    search: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)

    @field_validator("search")
    @classmethod
    def validate_search(cls, v: str | None) -> str | None:
        return normalize_comment(v)


class OperationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    account_name: str
    transfer_id: int | None
    category_id: int | None
    category_name: str | None
    operation_type: OperationType
    amount: Decimal
    operation_date: date
    comment: str | None
    created_at: datetime


class DuplicateWarning(BaseModel):
    message: str
    matching_operation_ids: list[int]


class OperationCreateResponse(BaseModel):
    operation: OperationRead
    duplicate_warning: DuplicateWarning | None = None


class OperationListResponse(BaseModel):
    total: int
    offset: int
    limit: int
    operations: list[OperationRead]


class EvaluateAmountRequest(BaseModel):
    expression: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Число или арифметическое выражение",
        examples=["1500 + 350 * 2"],
    )


class EvaluateAmount(BaseModel):
    expression: str
    amount: Decimal
