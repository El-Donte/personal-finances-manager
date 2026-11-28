from app.schemas.common import ErrorDetail


class AppError(Exception):
    def __init__(
            self,
            code: str,
            message: str,
            status_code: int = 400,
            details: list[ErrorDetail] | None = None
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []
        super().__init__(message)

class NotFoundError(AppError):
    def __init__(self,code: str = "NOT_FOUND", message: str = "Запись не найдена.") -> None:
        super().__init__(code, message, status_code=404)

class BusinessRuleError(AppError):
    def __init__(self,code: str, message: str, details: list[ErrorDetail] | None = None) -> None:
        super().__init__(code, message, status_code=409)

class ConflictError(AppError):
    def __init__(self,code: str, message: str, details: list[ErrorDetail] | None = None) -> None:
        super().__init__(code, message, status_code=422)