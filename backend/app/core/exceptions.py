from __future__ import annotations

from fastapi import status


class AppException(Exception):
    """Base structured application exception rendered by GlobalExceptionMiddleware."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "APP_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ValidationError(AppException):
    def __init__(self, message: str, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)


class UnauthorizedError(AppException):
    def __init__(self, message: str = "Xác thực không hợp lệ hoặc phiên đã hết hạn.", code: str = "UNAUTHORIZED") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_401_UNAUTHORIZED)


class ForbiddenError(AppException):
    def __init__(self, message: str = "Bạn không có quyền thực hiện thao tác này.", code: str = "FORBIDDEN") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_403_FORBIDDEN)


class NotFoundError(AppException):
    def __init__(self, message: str = "Không tìm thấy tài nguyên yêu cầu.", code: str = "NOT_FOUND") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_404_NOT_FOUND)


class ConflictError(AppException):
    def __init__(self, message: str = "Dữ liệu đã tồn tại.", code: str = "CONFLICT") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_409_CONFLICT)


class RateLimitError(AppException):
    def __init__(
        self,
        message: str = "Bạn đã gửi quá nhiều yêu cầu, vui lòng thử lại sau ít giây.",
        retry_after: int = 60,
    ) -> None:
        super().__init__(message, code="RATE_LIMIT_EXCEEDED", status_code=status.HTTP_429_TOO_MANY_REQUESTS)
        self.retry_after = retry_after


class ServiceUnavailableError(AppException):
    def __init__(self, message: str, code: str = "SERVICE_UNAVAILABLE") -> None:
        super().__init__(message, code=code, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
