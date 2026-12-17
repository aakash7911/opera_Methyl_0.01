from typing import Any

class AppError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "BAD_REQUEST",
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details

class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", details: Any | None = None) -> None:
        super().__init__(message=message, status_code=404, code="NOT_FOUND", details=details)

class ConflictError(AppError):
    def __init__(self, message: str = "Resource already exists", details: Any | None = None) -> None:
        super().__init__(message=message, status_code=409, code="CONFLICT", details=details)

class UnauthorizedError(AppError):
    def __init__(self, message: str = "Could not validate credentials", details: Any | None = None) -> None:
        super().__init__(message=message, status_code=401, code="UNAUTHORIZED", details=details)

class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action", details: Any | None = None) -> None:
        super().__init__(message=message, status_code=403, code="FORBIDDEN", details=details)
