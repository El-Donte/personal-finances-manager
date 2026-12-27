from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_analytics_service
from app.core.enums import DynamicsGranularity
from app.schemas.dto.analytics import (
    AnalyticsByCategoryResponse,
    AnalyticsDynamicsResponse,
    AnalyticsFilter,
    AnalyticsSummaryResponse,
    DashboardFilter,
    DashboardResponse,
    DynamicsFilter,
    PositiveAccountId,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])
dashboard_router = APIRouter(tags=["analytics"])

AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]

DateFromQuery = Annotated[
    date | None,
    Query(description="Начало периода (включительно)"),
]
DateToQuery = Annotated[
    date | None,
    Query(description="Конец периода (включительно)"),
]
AccountIdsQuery = Annotated[
    list[PositiveAccountId] | None,
    Query(description="Фильтр по ID счетов (параметр можно передать несколько раз)"),
]


@router.get(
    "/summary",
    response_model=AnalyticsSummaryResponse,
    summary="Сводка доходов, расходов и чистой разницы за период",
)
def get_summary(
    service: AnalyticsServiceDep,
    date_from: DateFromQuery = None,
    date_to: DateToQuery = None,
    account_ids: AccountIdsQuery = None,
) -> AnalyticsSummaryResponse:
    filters = AnalyticsFilter(
        date_from=date_from,
        date_to=date_to,
        account_ids=account_ids,
    )
    return service.get_summary(filters)


@router.get(
    "/by-category",
    response_model=AnalyticsByCategoryResponse,
    summary="Структура доходов и расходов по категориям и их доли",
)
def get_by_category(
    service: AnalyticsServiceDep,
    date_from: DateFromQuery = None,
    date_to: DateToQuery = None,
    account_ids: AccountIdsQuery = None,
) -> AnalyticsByCategoryResponse:
    filters = AnalyticsFilter(
        date_from=date_from,
        date_to=date_to,
        account_ids=account_ids,
    )
    return service.get_by_category(filters)


@router.get(
    "/dynamics",
    response_model=AnalyticsDynamicsResponse,
    summary="Динамика доходов и расходов по дням, неделям или месяцам",
)
def get_dynamics(
    service: AnalyticsServiceDep,
    date_from: DateFromQuery = None,
    date_to: DateToQuery = None,
    account_ids: AccountIdsQuery = None,
    granularity: Annotated[
        DynamicsGranularity,
        Query(description="Гранулярность группировки: day, week или month"),
    ] = DynamicsGranularity.DAY,
) -> AnalyticsDynamicsResponse:
    filters = DynamicsFilter(
        date_from=date_from,
        date_to=date_to,
        account_ids=account_ids,
        granularity=granularity,
    )
    return service.get_dynamics(filters)


@dashboard_router.get(
    "/dashboard",
    response_model=DashboardResponse,
    summary="Агрегированные данные для главного экрана",
)
def get_dashboard(
    service: AnalyticsServiceDep,
    date_from: DateFromQuery = None,
    date_to: DateToQuery = None,
    account_ids: AccountIdsQuery = None,
    as_of_date: Annotated[
        date | None,
        Query(description="Дата расчёта остатков счетов и выбора текущего бюджета"),
    ] = None,
    recent_limit: Annotated[
        int,
        Query(ge=1, le=50, description="Количество последних операций"),
    ] = 5,
) -> DashboardResponse:
    filters = DashboardFilter(
        date_from=date_from,
        date_to=date_to,
        account_ids=account_ids,
        as_of_date=as_of_date,
        recent_limit=recent_limit,
    )
    return service.get_dashboard(filters)
