#!/bin/sh
set -e

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

alembic upgrade head
exec uvicorn relwatch.api.app:create_app --factory \
    --host 0.0.0.0 --port "${PORT:-8000}" \
    --proxy-headers --forwarded-allow-ips="*"