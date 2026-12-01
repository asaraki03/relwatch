import asyncio
import logging
from typing import Annotated

import typer
from sqlalchemy.orm import Session, sessionmaker

from relwatch.config import get_settings
from relwatch.domain.errors import ConflictError, ValidationError
from relwatch.domain.models import Repo
from relwatch.services.collect import CollectReport, CollectService
from relwatch.services.passwords import hash_password
from relwatch.sources.github import GitHubClient, make_http_client
from relwatch.storage.db import make_engine, make_session_factory
from relwatch.storage.repositories import ReleaseRepository, RepoRepository
from relwatch.storage.seed import DEMO_PASSWORD, SEED_OWNER, seed_demo_data

app = typer.Typer(help="relwatch: трекер релізів open-source бібліотек.", no_args_is_help=True)


def _session_factory() -> sessionmaker[Session]:
    return make_session_factory(make_engine(get_settings().database_url))


@app.callback()
def main(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Детальний журнал.")] = False,
) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s %(message)s",
    )


@app.command()
def seed(
    password: Annotated[
        str,
        typer.Option(
            envvar="SEED_PASSWORD",
            help="Пароль демо-користувачів. На публічному сервері обов'язково свій.",
        ),
    ] = DEMO_PASSWORD,
) -> None:
    """Наповнити базу демонстраційними даними (повторний запуск не дублює)."""
    if len(password) < 8:
        typer.echo("Пароль має містити щонайменше 8 символів.", err=True)
        raise typer.Exit(1)
    with _session_factory()() as session:
        report = seed_demo_data(session, hash_password, password=password)
        session.commit()
    typer.echo(
        f"Додано: користувачів {report.users}, репозиторіїв {report.repos}, "
        f"релізів {report.releases}, підписок {report.subscriptions}, "
        f"переглядів {report.views}."
    )


@app.command("add-repo")
def add_repo(
    full_name: Annotated[str, typer.Argument(help="Репозиторій у форматі owner/name.")],
) -> None:
    """Додати репозиторій GitHub для відстеження."""
    try:
        repo = Repo.parse(full_name)
    except ValidationError as exc:
        typer.echo(f"Помилка: {exc}", err=True)
        raise typer.Exit(2) from exc
    with _session_factory()() as session:
        try:
            saved = RepoRepository(session).add(repo)
        except ConflictError as exc:
            typer.echo(f"Репозиторій {repo.full_name} вже відстежується.", err=True)
            raise typer.Exit(1) from exc
        session.commit()
    typer.echo(f"Додано {saved.full_name} (id={saved.id}).")


@app.command()
def collect(
    repo: Annotated[
        list[str] | None,
        typer.Option("--repo", "-r", help="owner/name; можна вказати кілька. Типово всі."),
    ] = None,
    max_pages: Annotated[
        int, typer.Option(help="Максимум сторінок (по 100 релізів) на репозиторій.")
    ] = 10,
) -> None:
    """Зібрати релізи з GitHub і вивести звіт."""
    report = asyncio.run(_collect(repo or [], max_pages))
    for r in report.repos:
        status = "OK" if r.error is None else f"ПОМИЛКА: {r.error}"
        typer.echo(
            f"{r.repo}: оброблено {r.fetched}, нових {r.inserted}, відхилено {r.rejected}, {status}"
        )
    typer.echo(
        f"Разом: репозиторіїв {len(report.repos)}, оброблено {report.fetched}, "
        f"нових {report.inserted}, відхилено {report.rejected}, з помилкою {report.failed}."
    )
    if report.failed:
        raise typer.Exit(1)


async def _collect(names: list[str], max_pages: int) -> CollectReport:
    settings = get_settings()
    token = settings.github_token.get_secret_value() if settings.github_token else None
    with _session_factory()() as session:
        repos_repo = RepoRepository(session)
        if names:
            repos = []
            for name in names:
                parsed = Repo.parse(name)
                found = repos_repo.get_by_full_name(parsed.owner, parsed.name)
                if found is None:
                    raise typer.BadParameter(f"{name} не відстежується, спершу: add-repo {name}")
                repos.append(found)
        else:
            # Демо-репозиторіїв із seed на GitHub немає, тож їх не збираємо.
            repos = [r for r in repos_repo.all() if r.owner != SEED_OWNER]
        async with make_http_client(token) as http:
            service = CollectService(
                GitHubClient(http, max_pages=max_pages), ReleaseRepository(session), session
            )
            return await service.collect(repos)
