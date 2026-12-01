import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from relwatch.domain.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    NotSubscribedError,
    PermissionDeniedError,
    ValidationError,
)
from relwatch.errors import RelwatchError
from relwatch.logging_setup import request_id_var

logger = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"

ERROR_MAP: list[tuple[type[RelwatchError], int, str, str]] = [
    (AuthenticationError, 401, "unauthorized", "Authentication required"),
    (PermissionDeniedError, 403, "forbidden", "Not enough permissions"),
    (ValidationError, 422, "validation-error", "Invalid data"),
    (NotFoundError, 404, "not-found", "Resource not found"),
    (NotSubscribedError, 409, "not-subscribed", "Not subscribed to the repository"),
    (ConflictError, 409, "conflict", "Conflict with current state"),
]


def problem(
    status: int,
    slug: str,
    title: str,
    detail: str | None = None,
    *,
    instance: str | None = None,
    **extra: object,
) -> JSONResponse:
    body: dict[str, object] = {"type": f"/problems/{slug}", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if instance:
        body["instance"] = instance
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_MEDIA_TYPE)


async def _relwatch_error(request: Request, exc: Exception) -> JSONResponse:
    for error_type, status, slug, title in ERROR_MAP:
        if isinstance(exc, error_type):
            response = problem(status, slug, title, str(exc), instance=request.url.path)
            if status == 401:
                response.headers["WWW-Authenticate"] = "Bearer"
            return response
    return await unhandled_error(request, exc)


async def _request_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return problem(
        422,
        "request-validation",
        "Request validation failed",
        "One or more fields are invalid.",
        instance=request.url.path,
        errors=errors,
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    response = problem(
        exc.status_code, f"http-{exc.status_code}", str(exc.detail), instance=request.url.path
    )
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    # Подробиці лише в журнал; клієнт бачить загальне повідомлення без стека.
    logger.exception("unhandled error", extra={"path": request.url.path})
    return problem(
        500,
        "internal-error",
        "Internal server error",
        instance=request.url.path,
        request_id=request_id_var.get(),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RelwatchError, _relwatch_error)
    app.add_exception_handler(RequestValidationError, _request_validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, unhandled_error)
