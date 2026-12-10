from typing import Any

from app.schemas.common import ErrorResponse

OpenAPIResponses = dict[int | str, dict[str, Any]]

_ERROR_CATALOG: OpenAPIResponses = {
    404: {"model": ErrorResponse, "description": "Запись не найдена"},
    409: {"model": ErrorResponse, "description": "Конфликт или нарушение целостности данных"},
    422: {"model": ErrorResponse, "description": "Ошибка валидации или бизнес-правил"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
    503: {"model": ErrorResponse, "description": "Сервис временно недоступен"},
}

COMMON_ERROR_RESPONSES: OpenAPIResponses = {
    422: _ERROR_CATALOG[422],
    500: _ERROR_CATALOG[500],
}


def build_error_responses(*codes: int) -> OpenAPIResponses:
    """Сформировать словарь OpenAPI-ответов для указанных HTTP-кодов ошибок."""
    return {code: _ERROR_CATALOG[code] for code in codes}
