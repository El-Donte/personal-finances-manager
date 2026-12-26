from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.dependencies import get_operation_service
from app.api.responses import build_error_responses
from app.core.enums import OperationType
from app.schemas.dto.operation import (
    EvaluateAmount,
    EvaluateAmountRequest,
    OperationCreate,
    OperationCreateResponse,
    OperationFilter,
    OperationListResponse,
    OperationRead,
    OperationUpdate,
)
from app.services.expression_parser import evaluate_expression
from app.services.operation_service import OperationService

router = APIRouter(prefix="/operations", tags=["operations"])

OperationServiceDep = Annotated[OperationService, Depends(get_operation_service)]
OperationIdPath = Annotated[int, Path(gt=0, description="Идентификатор операции")]


@router.get(
    "",
    response_model=OperationListResponse,
    summary="Журнал операций с фильтрацией и пагинацией",
)
def list_operations(
    service: OperationServiceDep,
    date_from: Annotated[
        date | None,
        Query(description="Начало периода (включительно)"),
    ] = None,
    date_to: Annotated[
        date | None,
        Query(description="Конец периода (включительно)"),
    ] = None,
    category_id: Annotated[
        int | None,
        Query(gt=0, description="Фильтр по ID категории"),
    ] = None,
    account_id: Annotated[
        int | None,
        Query(gt=0, description="Фильтр по ID счёта"),
    ] = None,
    operation_type: Annotated[
        OperationType | None,
        Query(description="Фильтр по типу операции"),
    ] = None,
    search: Annotated[
        str | None,
        Query(
            max_length=200,
            description="Поиск по комментарию, названию счёта или категории",
        ),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=200, description="Количество записей на странице"),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0, description="Смещение для пагинации"),
    ] = 0,
) -> OperationListResponse:
    filters = OperationFilter(
        date_from=date_from,
        date_to=date_to,
        category_id=category_id,
        account_id=account_id,
        operation_type=operation_type,
        search=search,
        limit=limit,
        offset=offset,
    )
    return service.list_operations(filters)


@router.post(
    "",
    response_model=OperationCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses=build_error_responses(404, 409),
    summary="Создать операцию дохода или расхода",
)
def create_operation(
    payload: OperationCreate,
    service: OperationServiceDep,
) -> OperationCreateResponse:
    return service.create_operation(payload)


@router.get(
    "/{operation_id}",
    response_model=OperationRead,
    responses=build_error_responses(404),
    summary="Получить операцию по ID",
)
def get_operation(
    operation_id: OperationIdPath,
    service: OperationServiceDep,
) -> OperationRead:
    return service.get_operation(operation_id)


@router.patch(
    "/{operation_id}",
    response_model=OperationRead,
    responses=build_error_responses(404, 409),
    summary="Изменить операцию дохода или расхода",
)
def update_operation(
    operation_id: OperationIdPath,
    payload: OperationUpdate,
    service: OperationServiceDep,
) -> OperationRead:
    return service.update_operation(operation_id, payload)


@router.delete(
    "/{operation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_error_responses(404, 409),
    summary="Удалить операцию дохода или расхода",
)
def delete_operation(
    operation_id: OperationIdPath,
    service: OperationServiceDep,
) -> None:
    service.delete_operation(operation_id)


@router.post(
    "/evaluate-amount",
    response_model=EvaluateAmount,
    summary="Высчитывание значений операций",
)
def evaluate_amount(
    payload: EvaluateAmountRequest,
) -> EvaluateAmount:
    amount = evaluate_expression(payload.expression)
    return EvaluateAmount(expression=payload.expression, amount=amount)
