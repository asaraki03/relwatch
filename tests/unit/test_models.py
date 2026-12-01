from datetime import UTC, datetime

import pytest

from relwatch.domain.errors import ValidationError
from relwatch.domain.models import Release, Repo, Role, User

NOW = datetime(2026, 12, 1, tzinfo=UTC)


class TestUser:
    def test_default_role_is_user(self) -> None:
        user = User(email="a@example.com", password_hash="h")
        assert user.role is Role.USER
        assert not user.is_admin

    def test_admin(self) -> None:
        assert User(email="a@example.com", password_hash="h", role=Role.ADMIN).is_admin

    @pytest.mark.parametrize("email", ["", "no-at", "a@b", "a b@c.d"])
    def test_rejects_invalid_email(self, email: str) -> None:
        with pytest.raises(ValidationError):
            User(email=email, password_hash="h")

    def test_rejects_empty_password_hash(self) -> None:
        with pytest.raises(ValidationError):
            User(email="a@example.com", password_hash="")


class TestRepo:
    def test_full_name(self) -> None:
        assert Repo(owner="pallets", name="flask").full_name == "pallets/flask"

    def test_parse(self) -> None:
        repo = Repo.parse(" python/cpython ")
        assert (repo.owner, repo.name) == ("python", "cpython")

    @pytest.mark.parametrize("full_name", ["flask", "/flask", "pallets/", "-bad/x", "a/b/c"])
    def test_parse_rejects_invalid(self, full_name: str) -> None:
        with pytest.raises(ValidationError):
            Repo.parse(full_name)

    @pytest.mark.parametrize("name", [".", "..", "with space", "x" * 101])
    def test_rejects_invalid_name(self, name: str) -> None:
        with pytest.raises(ValidationError):
            Repo(owner="ok", name=name)

    def test_rejects_naive_datetime(self) -> None:
        with pytest.raises(ValidationError):
            Repo(owner="ok", name="ok", created_at=datetime(2026, 1, 1))


class TestRelease:
    def make(self, **overrides: object) -> Release:
        fields: dict[str, object] = {
            "repo_id": 1,
            "github_id": 10,
            "tag": "v1.0.0",
            "published_at": NOW,
        }
        fields.update(overrides)
        return Release(**fields)  # type: ignore[arg-type]

    def test_title_falls_back_to_tag(self) -> None:
        assert self.make().title == "v1.0.0"
        assert self.make(name="First").title == "First"

    @pytest.mark.parametrize(
        "overrides",
        [
            {"github_id": 0},
            {"tag": "  "},
            {"tag": "x" * 256},
            {"published_at": datetime(2026, 1, 1)},
        ],
    )
    def test_invariants(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            self.make(**overrides)
