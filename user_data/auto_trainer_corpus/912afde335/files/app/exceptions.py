class AppException(Exception):
    def __init__(self, message: str, status_code: int = 400, error_code: str = "bad_request"):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(message)

class NotFoundException(AppException):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(message=message, status_code=404, error_code="not_found")

class ForbiddenException(AppException):
    def __init__(self, message: str = "Not permitted to access this resource"):
        super().__init__(message=message, status_code=403, error_code="forbidden")

class ConflictException(AppException):
    def __init__(self, message: str = "Resource already exists"):
        super().__init__(message=message, status_code=409, error_code="conflict")

class UnauthorizedException(AppException):
    def __init__(self, message: str = "Could not validate credentials"):
        super().__init__(message=message, status_code=401, error_code="unauthorized")
