# relwatch

Трекер релізів open-source бібліотек: збирає релізи з GitHub REST API,
дозволяє підписатися на репозиторій і позначити реліз переглянутим.

## Стек
Python 3.12+, FastAPI, SQLAlchemy 2.1, Alembic, PostgreSQL, httpx, Typer.

## Структура

```
src/relwatch/
├── domain/      # сутності та правила предметної області (без залежностей від БД)
├── storage/     # ORM-моделі, міграції Alembic, репозиторії
├── config.py    # налаштування зі змінних середовища
└── errors.py    # корінь ієрархії винятків
tests/
├── domain/      # модульні тести
└── storage/     # інтеграційні тести з PostgreSQL
```

## Розробка

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env

docker compose up -d db        # PostgreSQL (бази relwatch і relwatch_test)
alembic upgrade head           # створити схему з нуля

pytest --cov=relwatch          # тести з покриттям
ruff check . && ruff format --check .
mypy src tests
```
