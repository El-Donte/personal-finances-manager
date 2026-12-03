from datetime import datetime

from pydantic import BaseModel, Field, field_validator, ConfigDict

from app.core.utils import clean_name
from app.models.enums import CategoryType


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Название категории")
    category_type: CategoryType | None = Field(
        default=None,
        description="Тип (обязателен для корневой категории; у подкатегории наследуется от родителя)"
    )
    parent_id: int | None = Field(
        default=None,
        gt=0,
        description="ID родительской категории для создания подкатегории"
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str | None:
        return clean_name(v)

class CategoryUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Название категории")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str | None:
        return clean_name(value)

class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    parent_id: int
    category_type: CategoryType
    is_active: bool
    is_effectively_active: bool = Field(
        description="False, если деактивирована сама категория или любой из её родителей"
    )
    created_at: datetime



class CategoryTreeNode(CategoryRead):
    children: list[CategoryTreeNode] = Field(default_factory=list)