from fastapi import APIRouter

from app.api.v1.accounts import router as accounts_router
from app.api.v1.categories import router as categories_router

api_router = APIRouter()
api_router.include_router(accounts_router)
api_router.include_router(categories_router)