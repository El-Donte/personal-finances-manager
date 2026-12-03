import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AppError,
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.schemas.common import ErrorBody, ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)

_STATUS_CODE_MAP: dict[type[AppError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    BusinessRuleError: 422,
    ServiceUnavailableError: 503,
}


def _resolve_status_code(exception: AppError) -> int:
    for cls in type(exception).__mro__:
        if issubclass(cls, AppError) and cls in _STATUS_CODE_MAP:
            return _STATUS_CODE_MAP[cls]
    return 400


def _build_response(
    code: str,
    message: str,
    status_code: int,
    details: list[ErrorDetail] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            details=details or [],
        ),
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def app_error_handler(request: Request, exception: AppError) -> JSONResponse:
        details = [
            ErrorDetail(field=item.field, message=item.message)
            for item in exception.details
        ]
        return _build_response(
            code=exception.code,
            message=exception.message,
            status_code=_resolve_status_code(exception),
            details=details,
        )

    @app.exception_handler(RequestValidationError)
    def validation_error_handler(
        request: Request, exception: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                field=".".join(str(part) for part in err["loc"] if part != "body"),
                message=err["msg"],
            )
            for err in exception.errors()
        ]
        return _build_response(
            code="VALIDATION_ERROR",
            message="Проверьте корректность заполнения полей.",
            status_code=422,
            details=details,
        )

    @app.exception_handler(IntegrityError)
    def integrity_error_handler(request: Request, exception: IntegrityError) -> JSONResponse:
        logger.warning("Database integrity error on %s: %s", request.url.path, exception)
        return _build_response(
            code="INTEGRITY_ERROR",
            message=(
                "Операция нарушает ограничения целостности данных. "
                "Проверьте уникальность и связанные записи."
            ),
            status_code=409,
        )

    @app.exception_handler(Exception)
    def exception_handler(request: Request, exception: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s: %s", request.url.path, exception)
        return _build_response(
            code="INTERNAL_SERVER_ERROR",
            message="Внутренняя ошибка сервера. Попробуйте повторить действие позже.",
            status_code=500,
        )
