# relwatch

Трекер релізів open-source бібліотек. Збирає релізи з GitHub REST API, дає підписатися
на репозиторії, показує стрічку непереглянутих релізів і дозволяє позначати їх
переглянутими.

**Публічна версія:** https://relwatch.onrender.com/docs (безкоштовний сервер засинає
після 15 хвилин простою, перший запит може тривати близько хвилини).

## Можливості

| Вимога | Що реалізовано |
|---|---|
| FR-1 | Реєстрація, вхід (JWT), ролі `user` і `admin` |
| FR-2 | Адміністратор додає, перейменовує й видаляє репозиторії |
| FR-3 | Збір релізів з GitHub: повтори з експоненційною затримкою, ліміти запитів, без дублів |
| FR-4 | Перелік репозиторіїв (limit/offset) і релізів (курсор) з фільтрами на сервері |
| FR-5 | Ідемпотентна підписка та відписка |
| FR-6 | Стрічка непереглянутих релізів підписаних репозиторіїв |
| FR-7 | Ідемпотентна позначка «переглянуто» лише для підписаних репозиторіїв, у транзакції з блокуванням |
| FR-8 | CLI: `seed`, `add-repo`, `collect` зі звітом про оброблені й відхилені записи |

Також: помилки у форматі RFC 9457 (`application/problem+json`), JSON-журнали зі
скрізним `X-Request-ID`, `/healthz`, OpenAPI, резервне копіювання з перевіркою
відновлення в CI.

## Стек

Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17 (psycopg 3), httpx, Typer,
PyJWT, Argon2. Якість: pytest (покриття понад 95 %), mypy `--strict`, ruff, pre-commit,
GitHub Actions. Розгортання: Docker, Render, Neon.

## Архітектура

```mermaid
flowchart TB
    subgraph Інтерфейси
        API[api/ FastAPI]
        CLI[cli/ Typer]
    end
    SVC[services/ сценарії та протоколи]
    DOM[domain/ сутності й правила]
    subgraph Адаптери
        ST[storage/ SQLAlchemy]
        SRC[sources/ GitHub httpx]
    end
    API --> SVC
    CLI --> SVC
    SVC --> DOM
    ST --> DOM
    SRC --> DOM
    ST -. реалізує протоколи .-> SVC
    SRC -. реалізує протоколи .-> SVC
    ST --> PG[(PostgreSQL)]
    SRC --> GH[(GitHub REST API)]
```

Сервіси не імпортують SQLAlchemy, httpx чи FastAPI: потрібні їм можливості оголошено як
`Protocol`, а конкретні адаптери передаються ззовні. Межі шарів перевіряє
`tests/unit/test_architecture.py`. Рішення описано в [docs/adr](docs/adr/README.md).

### Модель даних

```mermaid
erDiagram
    users ||--o{ subscriptions : "підписується"
    repos ||--o{ subscriptions : ""
    repos ||--o{ releases : "має"
    users ||--o{ release_views : "переглядає"
    releases ||--o{ release_views : ""
    users {
        int id PK
        string email UK
        string password_hash
        string role
    }
    repos {
        int id PK
        string owner
        string name
    }
    releases {
        int id PK
        int repo_id FK
        bigint github_id
        string tag
        timestamptz published_at
        bool prerelease
    }
    subscriptions {
        int user_id PK
        int repo_id PK
    }
    release_views {
        int user_id PK
        int release_id PK
    }
```

## Швидкий старт (Docker)

Потрібен Docker Desktop.

```powershell
docker compose up --build -d --wait
docker compose run --rm api relwatch seed
```

- API та Swagger UI: http://localhost:8000/docs
- Демо-користувачі: `admin@relwatch.local`, `user1@relwatch.local` ... `user4@relwatch.local`,
  пароль `demo-password` (лише локально; на публічному сервері задано інший).

## Розробка

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install
copy .env.example .env          # і згенеруйте JWT_SECRET (див. коментар у файлі)

docker compose up -d db         # PostgreSQL на localhost:5433
alembic upgrade head
relwatch seed
uvicorn relwatch.api.app:create_app --factory --reload
```

Перевірки (те саме виконує CI):

```powershell
ruff check .
ruff format --check src tests
mypy src tests
pytest --cov
```

Інтеграційні тести працюють з базою `relwatch_test`, яку docker compose створює автоматично.

## Командний рядок

```powershell
relwatch seed [--password ...]        # демо-дані: 5 користувачів, 12 репозиторіїв, 300 релізів
relwatch add-repo psf/requests        # додати репозиторій для відстеження
relwatch collect [-r owner/name]      # зібрати релізи з GitHub і вивести звіт
```

Для `collect` бажано задати `GITHUB_TOKEN` у `.env`: без токена GitHub дозволяє
60 запитів на годину.

## API

Усі маршрути, крім `/healthz` і `/api/v1/auth/*`, потребують заголовка
`Authorization: Bearer <token>`. Повна специфікація: `/docs` і `/openapi.json`.

| Метод і шлях | Хто | Опис |
|---|---|---|
| `GET /healthz` | усі | стан сервісу та бази (200 або 503) |
| `POST /api/v1/auth/register` | усі | реєстрація (роль `user`) |
| `POST /api/v1/auth/login` | усі | отримати JWT |
| `GET /api/v1/auth/me` | user | поточний користувач |
| `GET /api/v1/repos` | user | репозиторії, `limit`/`offset` |
| `GET /api/v1/repos/{id}` | user | один репозиторій |
| `POST /api/v1/repos` | admin | додати репозиторій |
| `PUT /api/v1/repos/{id}` | admin | перейменувати |
| `DELETE /api/v1/repos/{id}` | admin | видалити разом з релізами |
| `PUT /api/v1/repos/{id}/subscription` | user | підписатися (201 або 200) |
| `DELETE /api/v1/repos/{id}/subscription` | user | відписатися (204) |
| `GET /api/v1/releases` | user | релізи: `repo_id`, `prerelease`, `published_from`, `published_to`, `tag`, `limit`, `cursor` |
| `GET /api/v1/releases/{id}` | user | один реліз |
| `GET /api/v1/feed` | user | непереглянуті релізи підписаних репозиторіїв |
| `PUT /api/v1/releases/{id}/view` | user | позначити переглянутим (201, 200; 409 без підписки) |

Помилки мають стабільне поле `type`, наприклад `/problems/not-subscribed`.

## Налаштування

| Змінна | Типово | Опис |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://relwatch:relwatch@localhost:5433/relwatch` | адреса бази; `postgres://` і `postgresql://` теж приймаються |
| `JWT_SECRET` | dev-значення | секрет підпису токенів, щонайменше 32 символи |
| `GITHUB_TOKEN` | немає | токен GitHub для `collect` |
| `LOG_LEVEL` | `INFO` | рівень журналу |
| `LOG_JSON` | `true` | `false` для звичайного тексту в консолі |
| `PORT` | `8000` | порт у контейнері (задає хостинг) |

## Розгортання

`render.yaml` описує сервіс Render: Docker-образ, `healthCheckPath: /healthz`,
автоматичне розгортання з `main`. База PostgreSQL на Neon; її адреса задана в Render
як `DATABASE_URL`. Під час старту контейнер застосовує міграції. Подробиці й
обґрунтування: [ADR 0006](docs/adr/0006-deployment-render-neon.md).

## Резервні копії

```powershell
.\deploy\backup.ps1                                  # копія в backups\
.\deploy\restore.ps1 -File backups\<файл>.dump       # відновлення
```

Процедура, політика й автоматична перевірка відновлення: [docs/backup.md](docs/backup.md).

## Структура

```
src/relwatch/
  domain/       сутності, помилки, фільтри
  services/     сценарії: auth, repos, releases, subscriptions, collect
  storage/      SQLAlchemy: таблиці, репозиторії, seed, міграції Alembic
  sources/      клієнт GitHub REST API
  api/          FastAPI: маршрути, залежності, помилки, middleware
  cli/          Typer
  config.py, logging_setup.py
tests/unit/         без бази й мережі
tests/integration/  з PostgreSQL
deploy/             entrypoint, скрипти резервного копіювання
docs/               вимоги, ADR, резервне копіювання
```