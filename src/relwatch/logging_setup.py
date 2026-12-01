import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

# ContextVar, а не глобальна змінна: кожен одночасний запит бачить власне значення.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Стандартні атрибути LogRecord; усе інше вважаємо додатковими полями (extra).
_SKIPPED_ATTRS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "color_message"}


class RequestIdFilter(logging.Filter):
    """Додає request_id поточного запиту до кожного запису журналу."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _SKIPPED_ATTRS and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", *, json_format: bool = True) -> None:
    """Налаштовує кореневий журнал. Повторний виклик замінює лише наш обробник."""
    handler = logging.StreamHandler()
    handler.set_name("relwatch")
    handler.addFilter(RequestIdFilter())
    if json_format:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")
        )

    root = logging.getLogger()
    for old in [h for h in root.handlers if h.get_name() == "relwatch"]:
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Журнали uvicorn перенаправляємо в наш формат.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # Журнал доступу uvicorn вимикаємо: його замінює наш middleware.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
