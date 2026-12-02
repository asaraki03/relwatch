from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Загальна стрічка: сортування й курсор (published_at, id) беруться з індексу.
    op.create_index("ix_releases_published_at_id", "releases", ["published_at", "id"])
    # Стрічка одного репозиторію: спочатку рівність по repo_id, далі той самий порядок.
    op.create_index(
        "ix_releases_repo_id_published_at_id",
        "releases",
        ["repo_id", "published_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_releases_repo_id_published_at_id", table_name="releases")
    op.drop_index("ix_releases_published_at_id", table_name="releases")
