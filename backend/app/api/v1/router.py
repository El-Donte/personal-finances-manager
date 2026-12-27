from fastapi import APIRouter

from app.api.responses import COMMON_ERROR_RESPONSES
from app.api.v1.accounts import router as accounts_router
from app.api.v1.analytics import dashboard_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.budgets import router as budgets_router
from app.api.v1.categories import router as categories_router
from app.api.v1.imports import router as imports_router
from app.api.v1.operations import router as operations_router
from app.api.v1.reconciliations import router as reconciliations_router
from app.api.v1.transfers import router as transfers_router

api_router = APIRouter(responses=COMMON_ERROR_RESPONSES)
api_router.include_router(accounts_router)
api_router.include_router(categories_router)
api_router.include_router(operations_router)
api_router.include_router(transfers_router)
api_router.include_router(reconciliations_router)
api_router.include_router(budgets_router)
api_router.include_router(imports_router)
api_router.include_router(analytics_router)
api_router.include_router(dashboard_router)
