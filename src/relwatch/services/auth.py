from collections.abc import Callable
from typing import Protocol

from relwatch.domain.errors import AuthenticationError, PermissionDeniedError, ValidationError
from relwatch.domain.models import Role, User
from relwatch.services.tokens import TokenService

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


class UserStore(Protocol):
    def add(self, user: User) -> User: ...

    def get(self, user_id: int) -> User | None: ...

    def get_by_email(self, email: str) -> User | None: ...


class Committer(Protocol):
    def commit(self) -> None: ...


class AuthService:
    def __init__(
        self,
        users: UserStore,
        tx: Committer,
        tokens: TokenService,
        *,
        hash_password: Callable[[str], str],
        verify_password: Callable[[str, str], bool],
    ) -> None:
        self._users = users
        self._tx = tx
        self._tokens = tokens
        self._hash = hash_password
        self._verify = verify_password

    def register(self, email: str, password: str) -> User:
        """Створює звичайного користувача. Адміністраторів створюють лише через seed/CLI."""
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            raise ValidationError(
                f"password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters"
            )
        user = self._users.add(
            User(email=email.strip().lower(), password_hash=self._hash(password), role=Role.USER)
        )
        self._tx.commit()
        return user

    def login(self, email: str, password: str) -> str:
        user = self._users.get_by_email(email.strip())
        # Однакова відповідь для «немає такого email» і «невірний пароль».
        if user is None or not self._verify(user.password_hash, password):
            raise AuthenticationError("invalid email or password")
        return self._tokens.issue(user)

    def authenticate(self, token: str) -> User:
        user = self._users.get(self._tokens.user_id(token))
        if user is None:
            raise AuthenticationError("user no longer exists")
        return user


def require_admin(user: User) -> User:
    if not user.is_admin:
        raise PermissionDeniedError("administrator role required")
    return user
