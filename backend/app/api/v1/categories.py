from typing import Annotated

from fastapi import APIRouter, Depends, Query, Path, status

from app.api.dependencies import get_category_service
from app.api.responses import build_error_responses
from app.core.enums import CategoryType
from app.schemas.dto.category import CategoryRead, CategoryTreeNode, CategoryCreate, CategoryUpdate
from app.services.category_service import CategoryService

router = APIRouter(prefix="/categories", tags=["categories"])

CategoryServiceDep = Annotated[CategoryService, Depends(get_category_service)]
CategoryIdPath = Annotated[int, Path(gt=0, description="Идентификатор категории")]
CategoryTypeAnnotation = Annotated[
    CategoryType | None,
    Query(
        description="Фильтр: тип категории",
    ),
]
OnlyActiveAnnotation = Annotated[
    bool,
    Query(
        description="Если true — вернуть только доступные для новых операций категории"
    ),
]

@router.get("", response_model=list[CategoryRead], summary="Плоский список категорий")
def list_categories(
    service: CategoryServiceDep,
    category_type: CategoryTypeAnnotation = None,
    only_active: OnlyActiveAnnotation = False,
) -> list[CategoryRead]:
    return service.list_categories(category_type=category_type, only_active=only_active)

@router.get(
    "/tree",
    response_model=list[CategoryTreeNode],
    summary="Дерево категорий и подкатегорий"
)
def list_tree_categories(
    service: CategoryServiceDep,
    category_type: CategoryTypeAnnotation = None,
    only_active: OnlyActiveAnnotation = False,
) -> list[CategoryTreeNode]:
    return service.get_category_tree(category_type=category_type, only_active=only_active)

@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CategoryRead,
    responses=build_error_responses(404, 409),
    summary="Создать категорию или подкатегорию",
)
def create_category(
    service: CategoryServiceDep,
    payload: CategoryCreate,
) -> CategoryRead:
    return service.create_category(payload)

@router.get(
    "/{category_id}",
    response_model=CategoryRead,
    responses=build_error_responses(404),
    summary="Получить категорию по ID",
)
def get_category(
    service: CategoryServiceDep,
    category_id: CategoryIdPath
) -> CategoryRead:
    return service.get_category(category_id)

@router.patch(
    "/{category_id}",
    response_model=CategoryRead,
    responses=build_error_responses(404, 409),
    summary="Переименовать категорию",
)
def rename_category(
    service: CategoryServiceDep,
    category_id: CategoryIdPath,
    payload: CategoryUpdate,
) -> CategoryRead:
    return service.rename_category(category_id, payload)

@router.post(
    "/{category_id}/deactivate",
    status_code=status.HTTP_200_OK,
    response_model=CategoryRead,
    responses=build_error_responses(404),
    summary="Деактивировать категорию (вместо физического удаления)",
)
def deactivate_category(
    service: CategoryServiceDep,
    category_id: CategoryIdPath,
) -> CategoryRead:
    return service.deactivate_category(category_id)


