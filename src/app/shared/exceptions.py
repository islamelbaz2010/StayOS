from fastapi import HTTPException, status


class StayOSError(Exception):
    code: str | None = None

    def __init__(self, *args: object, code: str | None = None) -> None:
        super().__init__(*args)
        if code is not None:
            self.code = code


class NotFoundError(StayOSError):
    pass


class ValidationError(StayOSError):
    pass


class RateLimitError(ValidationError):
    pass


class AuthenticationError(StayOSError):
    pass


class AuthorizationError(StayOSError):
    pass


class ConflictError(StayOSError):
    pass


class QuoteRequiredError(ConflictError):
    code = "QUOTE_REQUIRED"


class QuoteUnavailableError(ConflictError):
    def __init__(self, *args: object, code: str = "QUOTE_UNAVAILABLE") -> None:
        super().__init__(*args, code=code)


class QuoteTermsChangedError(ConflictError):
    code = "QUOTE_TERMS_CHANGED"


class IdempotencyConflictError(ConflictError):
    code = "IDEMPOTENCY_KEY_REUSED"


class PaymentError(StayOSError):
    pass


class ServiceUnavailableError(StayOSError):
    pass


def to_http_exception(exc: StayOSError) -> HTTPException:
    if isinstance(exc, NotFoundError):
        status_code = status.HTTP_404_NOT_FOUND
    elif isinstance(exc, RateLimitError):
        status_code = status.HTTP_429_TOO_MANY_REQUESTS
    elif isinstance(exc, ValidationError):
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif isinstance(exc, AuthenticationError):
        status_code = status.HTTP_401_UNAUTHORIZED
    elif isinstance(exc, AuthorizationError):
        status_code = status.HTTP_403_FORBIDDEN
    elif isinstance(exc, ConflictError):
        status_code = status.HTTP_409_CONFLICT
    elif isinstance(exc, PaymentError):
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif isinstance(exc, ServiceUnavailableError):
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    else:
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

    detail: object = str(exc)
    if exc.code:
        detail = {"code": exc.code, "message": str(exc)}
    return HTTPException(status_code=status_code, detail=detail)
