import time

import jwt
import pytest

from relwatch.domain.errors import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from relwatch.domain.models import Role, User
from relwatch.services.auth import AuthService, require_admin
from relwatch.services.tokens import TokenService

SECRET = "unit-test-secret-at-least-32-bytes-long"


class FakeUsers:
    def __init__(self) -> None:
        self.by_id: dict[int, User] = {}

    def add(self, user: User) -> User:
        if self.get_by_email(user.email):
            raise ConflictError("user already exists")
        saved = User(
            id=len(self.by_id) + 1,
            email=user.email,
            password_hash=user.password_hash,
            role=user.role,
        )
        self.by_id[saved.id or 0] = saved
        return saved

    def get(self, user_id: int) -> User | None:
        return self.by_id.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return next((u for u in self.by_id.values() if u.email == email.lower()), None)


class FakeTx:
    commits = 0

    def commit(self) -> None:
        self.commits += 1


class Clock:
    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now


def plain_hash(password: str) -> str:
    return f"h:{password}"


def plain_verify(password_hash: str, password: str) -> bool:
    return password_hash == f"h:{password}"


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(clock: Clock) -> AuthService:
    return AuthService(
        FakeUsers(),
        FakeTx(),
        TokenService(SECRET, ttl_seconds=60, clock=clock),
        hash_password=plain_hash,
        verify_password=plain_verify,
    )


def test_register_login_authenticate(service: AuthService) -> None:
    user = service.register(" Alice@Example.com ", "long-password")
    assert user.email == "alice@example.com"
    assert user.role is Role.USER
    assert user.password_hash != "long-password"
    token = service.login("alice@example.com", "long-password")
    assert service.authenticate(token) == user


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_password_length(service: AuthService, password: str) -> None:
    with pytest.raises(ValidationError):
        service.register("a@example.com", password)


def test_duplicate_email(service: AuthService) -> None:
    service.register("a@example.com", "long-password")
    with pytest.raises(ConflictError):
        service.register("A@example.com", "other-password")


@pytest.mark.parametrize(
    ("email", "password"), [("a@example.com", "wrong-password"), ("b@example.com", "x" * 8)]
)
def test_login_fails_the_same_way(service: AuthService, email: str, password: str) -> None:
    service.register("a@example.com", "long-password")
    with pytest.raises(AuthenticationError, match="invalid email or password"):
        service.login(email, password)


def test_expired_token(service: AuthService, clock: Clock) -> None:
    service.register("a@example.com", "long-password")
    clock.now -= 120
    token = service.login("a@example.com", "long-password")
    with pytest.raises(AuthenticationError):
        service.authenticate(token)


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        jwt.encode(
            {"sub": "1", "exp": 9_999_999_999},
            "another-secret-that-is-also-32-bytes-long",
            algorithm="HS256",
        ),
        jwt.encode({"exp": 9_999_999_999}, SECRET, algorithm="HS256"),
        jwt.encode({"sub": "abc", "exp": 9_999_999_999}, SECRET, algorithm="HS256"),
    ],
)
def test_invalid_tokens(service: AuthService, token: str) -> None:
    with pytest.raises(AuthenticationError):
        service.authenticate(token)


def test_token_for_deleted_user(clock: Clock) -> None:
    tokens = TokenService(SECRET, clock=clock)
    service = AuthService(
        FakeUsers(), FakeTx(), tokens, hash_password=plain_hash, verify_password=plain_verify
    )
    ghost = User(id=42, email="g@example.com", password_hash="h")
    with pytest.raises(AuthenticationError):
        service.authenticate(tokens.issue(ghost))


def test_cannot_issue_token_for_unsaved_user() -> None:
    with pytest.raises(ValueError):
        TokenService(SECRET).issue(User(email="a@example.com", password_hash="h"))


def test_require_admin() -> None:
    admin = User(id=1, email="a@example.com", password_hash="h", role=Role.ADMIN)
    assert require_admin(admin) is admin
    with pytest.raises(PermissionDeniedError):
        require_admin(User(id=2, email="b@example.com", password_hash="h"))
