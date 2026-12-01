FROM python:3.12-slim AS build
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000
WORKDIR /app
# Окремий користувач без прав root.
RUN useradd --create-home --uid 10001 relwatch
COPY --from=build /opt/venv /opt/venv
COPY alembic.ini ./
COPY src ./src
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
# Файл могли зберегти на Windows з CRLF; sh у Linux їх не розуміє.
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh
USER relwatch
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz', timeout=4)"
ENTRYPOINT ["sh", "/usr/local/bin/entrypoint.sh"]