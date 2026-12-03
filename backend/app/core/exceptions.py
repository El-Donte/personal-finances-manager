from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorDetailItem:
    field: str | None
    message: str


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details or []
        super().__init__(message)


class NotFoundError(AppError):
    def __init__(
        self,
        code: str = "NOT_FOUND",
        message: str = "Запись не найдена.",
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, details=details)


class ConflictError(AppError):
    def __init__(
        self,
        code: str = "CONFLICT",
        message: str = "Конфликт данных.",
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, details=details)


class BusinessRuleError(AppError):
    def __init__(
        self,
        code: str,
        message: str,
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, details=details)


class ServiceUnavailableError(AppError):
    def __init__(
        self,
        code: str = "SERVICE_UNAVAILABLE",
        message: str = "Сервис временно недоступен.",
        details: list[ErrorDetailItem] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, details=details)
