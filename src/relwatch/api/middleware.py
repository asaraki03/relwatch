import logging
import re
import time
import uuid

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from relwatch.api.errors import unhandled_error
from relwatch.logging_setup import request_id_var

REQUEST_ID_HEADER = "X-Request-ID"
# Приймаємо ідентифікатор від клієнта лише в безпечному форматі.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("relwatch.access")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Призначає кожному запиту request_id і записує рядок журналу доступу."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                # Відповідаємо 500 тут, поки request_id ще відомий.
                response = await unhandled_error(request, exc)
            response.headers[REQUEST_ID_HEADER] = request_id
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            return response
        finally:
            request_id_var.reset(token)
