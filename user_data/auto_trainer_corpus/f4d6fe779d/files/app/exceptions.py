from typing import Optional, Any

class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: Optional[Any] = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)

class ConflictError(AppError):
    def __init__(self, message: str, details: Optional[Any] = None):
        super().__init__(status_code=409, code="CONFLICT", message=message, details=details)

class UnauthorizedError(AppError):
    def __init__(self, message: str = "Invalid or expired credentials", details: Optional[Any] = None):
        super().__init__(status_code=401, code="UNAUTHORIZED", message=message, details=details)

class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have permission to access this resource", details: Optional[Any] = None):
        super().__init__(status_code=403, code="FORBIDDEN", message=message, details=details)

class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", details: Optional[Any] = None):
        super().__init__(status_code=404, code="NOT_FOUND", message=message, details=details)
