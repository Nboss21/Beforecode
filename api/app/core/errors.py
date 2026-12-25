from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base application error rendered into the standard JSON error envelope."""

    status: int = 400
    code: str = "BAD_REQUEST"
    message: str = "Request is not valid"

    def __init__(self, message: str | None = None, fields: dict[str, str] | None = None):
        self.message = message or self.message
        self.fields = fields or {}
        super().__init__(self.message)


class BadRequest(AppError):
    status, code, message = 400, "BAD_REQUEST", "Request is not valid"


class Unauthorized(AppError):
    status, code, message = 401, "UNAUTHORIZED", "Authentication required"


class Forbidden(AppError):
    status, code, message = 403, "FORBIDDEN", "Not allowed"


class NotFound(AppError):
    status, code, message = 404, "NOT_FOUND", "Not found"


class Conflict(AppError):
    status, code, message = 409, "CONFLICT", "Conflict"


class Locked(AppError):
    status, code, message = 423, "LOCKED", "Section is locked"


class RateLimited(AppError):
    status, code, message = 429, "RATE_LIMITED", "Too many requests"


def _correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", "unknown")


def register_exception_handlers(app: FastAPI) -> None:
    """Register standard error handlers, overriding FastAPI's 422 with 400."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": exc.message,
                "fields": exc.fields,
                "correlation_id": _correlation_id(request),
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc = [
                str(part)
                for part in err.get("loc", [])
                if part not in ("body", "query", "path")
            ]
            field_name = ".".join(loc) if loc else "request"
            if field_name not in fields:
                fields[field_name] = err.get("msg", "Invalid value")
        return JSONResponse(
            status_code=400,
            content={
                "code": "VALIDATION_ERROR",
                "message": "Validation failed",
                "fields": fields,
                "correlation_id": _correlation_id(request),
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "fields": {},
                "correlation_id": _correlation_id(request),
            },
        )
