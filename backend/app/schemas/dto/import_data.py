from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import ImportBatchStatus
from app.core.utils import clean_name, normalize_comment


def _normalize_reference_mapping(value: dict[str, int]) -> dict[str, int]:
    normalized: dict[str, int] = {}
    for raw_key, entity_id in value.items():
        key = raw_key.strip()
        if not key:
            raise ValueError("Название в сопоставлении не может быть пустым.")
        if key in normalized:
            raise ValueError(f"Повторяющееся название в сопоставлении: {key}.")
        if entity_id <= 0:
            raise ValueError(f"ID для '{key}' должен быть положительным числом.")
        normalized[key] = entity_id
    return normalized


class ImportBatchUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    import_status: ImportBatchStatus
    encoding: str
    delimiter: str
    columns: list[str]
    total_rows: int
    created_at: datetime


class ImportColumnMapping(BaseModel):
    date: str = Field(..., min_length=1, description="Колонка с датой операции")
    amount: str = Field(..., min_length=1, description="Колонка с суммой")
    operation_type: str = Field(..., min_length=1, description="Колонка с типом (income/expense)")
    account: str = Field(..., min_length=1, description="Колонка со счётом")
    category: str = Field(..., min_length=1, description="Колонка с категорией")
    comment: str | None = Field(default=None, description="Колонка с комментарием")

    @field_validator("date", "amount", "operation_type", "account", "category")
    @classmethod
    def validate_required_column(cls, value: str) -> str:
        return clean_name(value)

    @field_validator("comment")
    @classmethod
    def validate_optional_comment(cls, value: str | None) -> str | None:
        return normalize_comment(value)

    @model_validator(mode="after")
    def validate_unique_columns(self) -> "ImportColumnMapping":
        assigned = [
            self.date,
            self.amount,
            self.operation_type,
            self.account,
            self.category,
        ]
        if self.comment is not None:
            assigned.append(self.comment)

        seen: set[str] = set()
        duplicates: list[str] = []
        for column in assigned:
            if column in seen and column not in duplicates:
                duplicates.append(column)
            seen.add(column)

        if duplicates:
            raise ValueError(
                f"Колонки CSV не должны повторяться в сопоставлении: {', '.join(duplicates)}."
            )
        return self


class ImportMappingRequest(BaseModel):
    column_mapping: ImportColumnMapping
    account_mapping: dict[str, int] = Field(
        default_factory=dict,
        description="Ручное сопоставление названий счетов из CSV с ID счетов в БД",
    )
    category_mapping: dict[str, int] = Field(
        default_factory=dict,
        description="Ручное сопоставление названий категорий из CSV с ID категорий в БД",
    )

    @field_validator("account_mapping", "category_mapping")
    @classmethod
    def validate_reference_mapping(cls, value: dict[str, int]) -> dict[str, int]:
        return _normalize_reference_mapping(value)


class ImportMappingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    import_status: ImportBatchStatus
    column_mapping: ImportColumnMapping
    account_mapping: dict[str, int]
    category_mapping: dict[str, int]
    total_rows: int
    unmatched_accounts: list[str] = Field(default_factory=list)
    unmatched_categories: list[str] = Field(default_factory=list)

