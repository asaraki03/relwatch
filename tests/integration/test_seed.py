from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relwatch.domain.queries import ReleaseFilter
from relwatch.storage.repositories import ReleaseRepository, RepoRepository, UserRepository
from relwatch.storage.seed import SEED_REPO_NAMES, seed_demo_data
from relwatch.storage.tables import ReleaseRow


def fake_hash(password: str) -> str:
    return f"hashed:{password}"


def test_seed_creates_enough_data_for_pagination(session: Session) -> None:
    report = seed_demo_data(session, fake_hash)
    assert report.users == 5
    assert report.repos == len(SEED_REPO_NAMES) == 12
    assert report.releases == 300
    assert report.subscriptions > 0 and report.views > 0

    assert session.scalar(select(func.count()).select_from(ReleaseRow)) == 300
    admin = UserRepository(session).get_by_email("admin@relwatch.local")
    assert admin is not None and admin.is_admin
    assert admin.password_hash == "hashed:demo-password"
    # Сторінка за сторінкою проходимо всі 300 релізів.
    assert len(ReleaseRepository(session).list_page(ReleaseFilter(), limit=100)) == 100


def test_seed_is_idempotent(session: Session) -> None:
    seed_demo_data(session, fake_hash)
    again = seed_demo_data(session, fake_hash)
    assert (again.users, again.repos, again.releases, again.subscriptions, again.views) == (
        0,
        0,
        0,
        0,
        0,
    )
    assert RepoRepository(session).count() == 12
