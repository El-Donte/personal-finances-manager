from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.dependencies import get_account_service
from app.api.responses import build_error_responses
from app.schemas.dto.account import (
    AccountBalanceRead,
    AccountCreate,
    AccountRead,
    AccountUpdate,
)
from app.services.account_service import AccountService

router = APIRouter(prefix="/accounts", tags=["accounts"])

AccountServiceDep = Annotated[AccountService, Depends(get_account_service)]
AccountIdPath = Annotated[int, Path(gt=0, description="Идентификатор счёта")]


@router.get("", response_model=list[AccountRead], summary="Список счетов с расчётными остатками")
def list_accounts(
    service: AccountServiceDep,
    is_archived: Annotated[
        bool | None,
        Query(
            description="Фильтр: false — только активные, true — только архивные, пусто — все",
        ),
    ] = None,
    as_of_date: Annotated[
        date | None,
        Query(description="Дата расчёта остатка (по умолчанию — текущая дата)"),
    ] = None,
) -> list[AccountRead]:
    return service.list_accounts(is_archived=is_archived, as_of_date=as_of_date)


@router.post(
    "",
    response_model=AccountRead,
    status_code=status.HTTP_201_CREATED,
    responses=build_error_responses(409),
    summary="Создать счёт (с опциональным начальным остатком)",
)
def create_account(
    payload: AccountCreate,
    service: AccountServiceDep,
) -> AccountRead:
    return service.create_account(payload)


@router.get(
    "/{account_id}",
    response_model=AccountRead,
    responses=build_error_responses(404),
    summary="Получить счёт по ID",
)
def get_account(
    account_id: AccountIdPath,
    service: AccountServiceDep,
    as_of_date: Annotated[date | None, Query()] = None,
) -> AccountRead:
    return service.get_account(account_id, as_of_date=as_of_date)


@router.patch(
    "/{account_id}",
    response_model=AccountRead,
    responses=build_error_responses(404, 409),
    summary="Изменить название и тип счёта",
)
def update_account(
    account_id: AccountIdPath,
    payload: AccountUpdate,
    service: AccountServiceDep,
) -> AccountRead:
    return service.update_account(account_id, payload)


@router.post(
    "/{account_id}/archive",
    response_model=AccountRead,
    responses=build_error_responses(404),
    summary="Архивировать счёт",
)
def archive_account(
    account_id: AccountIdPath,
    service: AccountServiceDep,
) -> AccountRead:
    return service.archive_account(account_id)


@router.get(
    "/{account_id}/balance",
    response_model=AccountBalanceRead,
    responses=build_error_responses(404),
    summary="Получить расчётный остаток счёта на дату",
)
def get_account_balance(
    account_id: AccountIdPath,
    service: AccountServiceDep,
    as_of_date: Annotated[date | None, Query()] = None,
) -> AccountBalanceRead:
    return service.get_balance(account_id, as_of_date=as_of_date)
