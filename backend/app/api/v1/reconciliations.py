from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.dependencies import get_reconciliation_service
from app.api.responses import build_error_responses
from app.core.enums import ReconciliationStatus
from app.schemas.dto.reconciliation import (
    ReconciliationCreate,
    ReconciliationFilter,
    ReconciliationListResponse,
    ReconciliationRead,
)
from app.services.reconciliation_service import ReconciliationService

router = APIRouter(tags=["reconciliations"])

ReconciliationServiceDep = Annotated[
    ReconciliationService, Depends(get_reconciliation_service)
]
AccountIdPath = Annotated[int, Path(gt=0, description="Идентификатор счёта")]


@router.get(
    "/reconciliations",
    response_model=ReconciliationListResponse,
    summary="История сверок остатков с фильтрацией и пагинацией",
)
def list_reconciliations(
    service: ReconciliationServiceDep,
    account_id: Annotated[
        int | None,
        Query(gt=0, description="Фильтр по ID счёта"),
    ] = None,
    recon_status: Annotated[
        ReconciliationStatus | None,
        Query(alias="status", description="Фильтр по статусу сверки"),
    ] = None,
    date_from: Annotated[
        date | None,
        Query(description="Начало периода сверки (включительно)"),
    ] = None,
    date_to: Annotated[
        date | None,
        Query(description="Конец периода сверки (включительно)"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=200, description="Количество записей на странице"),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0, description="Смещение для пагинации"),
    ] = 0,
) -> ReconciliationListResponse:
    filters = ReconciliationFilter(
        account_id=account_id,
        status=recon_status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return service.list_reconciliations(filters)


@router.post(
    "/reconciliations",
    response_model=ReconciliationRead,
    status_code=status.HTTP_201_CREATED,
    responses=build_error_responses(404, 409),
    summary="Выполнить сверку остатка счёта на дату",
)
def create_reconciliation(
    payload: ReconciliationCreate,
    service: ReconciliationServiceDep,
) -> ReconciliationRead:
    return service.create_reconciliation(payload)


@router.get(
    "/accounts/{account_id}/reconciliations",
    response_model=ReconciliationListResponse,
    responses=build_error_responses(404),
    summary="История сверок по выбранному счёту",
)
def list_account_reconciliations(
    account_id: AccountIdPath,
    service: ReconciliationServiceDep,
    recon_status: Annotated[
        ReconciliationStatus | None,
        Query(alias="status", description="Фильтр по статусу сверки"),
    ] = None,
    date_from: Annotated[
        date | None,
        Query(description="Начало периода сверки (включительно)"),
    ] = None,
    date_to: Annotated[
        date | None,
        Query(description="Конец периода сверки (включительно)"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=200, description="Количество записей на странице"),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0, description="Смещение для пагинации"),
    ] = 0,
) -> ReconciliationListResponse:
    filters = ReconciliationFilter(
        status=recon_status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return service.list_account_reconciliations(account_id, filters)
