from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from app.api.dependencies import get_budget_service
from app.api.responses import build_error_responses
from app.core.enums import PeriodType
from app.schemas.dto.budget import (
    BudgetPeriodCreate,
    BudgetPeriodRead,
    BudgetPlanFactResponse,
    BudgetPlanRead,
    BudgetPlanUpsert,
)
from app.services.budget_service import BudgetService

router = APIRouter(prefix="/budgets", tags=["budgets"])

BudgetServiceDep = Annotated[BudgetService, Depends(get_budget_service)]
PeriodIdPath = Annotated[int, Path(gt=0, description="Идентификатор бюджетного периода")]


@router.get(
    "/periods",
    response_model=list[BudgetPeriodRead],
    summary="Список бюджетных периодов",
)
def list_periods(
    service: BudgetServiceDep,
    period_type: Annotated[
        PeriodType | None,
        Query(description="Фильтр по типу периода (week, month, year)"),
    ] = None,
) -> list[BudgetPeriodRead]:
    return service.list_periods(period_type=period_type)


@router.post(
    "/periods",
    response_model=BudgetPeriodRead,
    status_code=status.HTTP_201_CREATED,
    responses=build_error_responses(409),
    summary="Создать бюджетный период",
)
def create_period(
    payload: BudgetPeriodCreate,
    service: BudgetServiceDep,
) -> BudgetPeriodRead:
    return service.create_period(payload)


@router.get(
    "/periods/{period_id}/plans",
    response_model=list[BudgetPlanRead],
    responses=build_error_responses(404),
    summary="Список плановых лимитов бюджетного периода",
)
def list_plans(
    period_id: PeriodIdPath,
    service: BudgetServiceDep,
) -> list[BudgetPlanRead]:
    return service.list_plans(period_id)


@router.put(
    "/periods/{period_id}/plans",
    response_model=BudgetPlanRead,
    responses=build_error_responses(404, 409),
    summary="Задать или обновить лимит бюджета по категории",
)
def upsert_plan(
    period_id: PeriodIdPath,
    payload: BudgetPlanUpsert,
    service: BudgetServiceDep,
) -> BudgetPlanRead:
    return service.upsert_plan(period_id, payload)


@router.delete(
    "/periods/{period_id}/plans",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=build_error_responses(404),
    summary="Удалить лимит бюджета по категории",
)
def delete_plan(
    period_id: PeriodIdPath,
    service: BudgetServiceDep,
    category_id: Annotated[
        int,
        Query(gt=0, description="Идентификатор категории"),
    ],
) -> None:
    service.delete_plan(period_id, category_id)


@router.get(
    "/periods/{period_id}/plan-fact",
    response_model=BudgetPlanFactResponse,
    responses=build_error_responses(404),
    summary="Отчёт План/Факт по бюджетному периоду",
)
def get_plan_fact(
    period_id: PeriodIdPath,
    service: BudgetServiceDep,
) -> BudgetPlanFactResponse:
    return service.get_plan_fact(period_id)
