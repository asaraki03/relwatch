from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from relwatch.domain.models import Release, ReleaseView, Repo, Role, Subscription, User
from relwatch.domain.queries import ReleaseFilter
from relwatch.storage.repositories import (
    ReleaseRepository,
    ReleaseViewRepository,
    RepoRepository,
    SubscriptionRepository,
    UserRepository,
)

# Власник демо-репозиторіїв: таких репозиторіїв на GitHub немає, збір їх пропускає.
SEED_OWNER = "relwatch-demo"
DEMO_PASSWORD = "demo-password"  # лише для локальної демонстрації, не для продакшну
SEED_REPO_NAMES = (
    "http-kit",
    "orm-lite",
    "task-queue",
    "json-tools",
    "cli-forge",
    "auth-core",
    "cache-box",
    "log-stream",
    "web-socket",
    "test-suite",
    "img-proc",
    "geo-utils",
)
BASE_DATE = datetime(2026, 11, 1, tzinfo=UTC)


@dataclass
class SeedReport:
    users: int = 0
    repos: int = 0
    releases: int = 0
    subscriptions: int = 0
    views: int = 0


def demo_releases(repo_id: int, repo_index: int, count: int) -> list[Release]:
    """Релізи одного репозиторію: від найновішого до найстарішого, раз на тиждень."""
    releases = []
    for i in range(count):
        version = count - i
        releases.append(
            Release(
                repo_id=repo_id,
                github_id=(repo_index + 1) * 10_000 + version,
                tag=f"v{version // 10}.{version % 10}.0",
                name=f"Release {version // 10}.{version % 10}",
                published_at=BASE_DATE - timedelta(days=7 * i, hours=repo_index),
                prerelease=version % 5 == 0,
                body="Seed data for local development.",
            )
        )
    return releases


def seed_demo_data(
    session: Session, hash_password: Callable[[str], str], *, releases_per_repo: int = 25
) -> SeedReport:
    """Наповнює базу демо-даними. Транзакцією керує той, хто викликає (commit).

    Функцію хешування передають ззовні, щоб шар зберігання не залежав від сервісів.
    """
    report = SeedReport()
    users_repo = UserRepository(session)
    repos_repo = RepoRepository(session)
    releases_repo = ReleaseRepository(session)
    subs_repo = SubscriptionRepository(session)
    views_repo = ReleaseViewRepository(session)

    users: list[User] = []
    password_hash: str | None = None
    for i in range(5):
        email = "admin@relwatch.local" if i == 0 else f"user{i}@relwatch.local"
        user = users_repo.get_by_email(email)
        if user is None:
            password_hash = password_hash or hash_password(DEMO_PASSWORD)
            role = Role.ADMIN if i == 0 else Role.USER
            user = users_repo.add(User(email=email, password_hash=password_hash, role=role))
            report.users += 1
        users.append(user)

    repos: list[Repo] = []
    for index, name in enumerate(SEED_REPO_NAMES):
        repo = repos_repo.get_by_full_name(SEED_OWNER, name)
        if repo is None:
            repo = repos_repo.add(Repo(owner=SEED_OWNER, name=name))
            report.repos += 1
        assert repo.id is not None
        report.releases += releases_repo.add_many(demo_releases(repo.id, index, releases_per_repo))
        repos.append(repo)

    for user_index, user in enumerate(users[1:], start=1):
        assert user.id is not None
        followed = [r for i, r in enumerate(repos) if (i + user_index) % 3 == 0]
        for repo in followed:
            assert repo.id is not None
            report.subscriptions += subs_repo.add(Subscription(user_id=user.id, repo_id=repo.id))
        # Кілька найновіших релізів першого підписаного репозиторію вже переглянуто.
        first = followed[0]
        newest = releases_repo.list_page(ReleaseFilter(repo_id=first.id), limit=5)
        for release in newest:
            assert release.id is not None
            report.views += views_repo.add(ReleaseView(user_id=user.id, release_id=release.id))
    return report
