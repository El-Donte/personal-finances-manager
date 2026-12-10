from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.error_handler import register_error_handlers
from app.api.responses import build_error_responses
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.logger import setup_logging
from app.db.session import engine, get_db

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s (%s)", settings.app_title, settings.app_env)
    yield
    engine.dispose()
    logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    lifespan=lifespan,
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
)

register_error_handlers(app)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get(
    "/health",
    tags=["system"],
    responses=build_error_responses(503, 500),
    summary="Проверка состояния API и БД",
)
def healthcheck(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Database healthcheck failed")
        raise ServiceUnavailableError(
            code="DATABASE_UNAVAILABLE",
            message="База данных временно недоступна.",
        ) from exc
    return {"status": "ok", "database": "connected"}