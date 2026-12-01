import time
from collections.abc import Callable

import jwt

from relwatch.domain.errors import AuthenticationError
from relwatch.domain.models import User

ALGORITHM = "HS256"


class TokenService:
    def __init__(
        self,
        secret: str,
        *,
        ttl_seconds: int = 3600,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._secret = secret
        self._ttl = ttl_seconds
        self._clock = clock

    def issue(self, user: User) -> str:
        if user.id is None:
            raise ValueError("cannot issue a token for an unsaved user")
        now = int(self._clock())
        claims = {"sub": str(user.id), "role": user.role.value, "iat": now, "exp": now + self._ttl}
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def user_id(self, token: str) -> int:
        """Повертає id користувача з токена або кидає AuthenticationError."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                options={"require": ["sub", "exp"]},
                leeway=0,
            )
            return int(claims["sub"])
        except (jwt.PyJWTError, ValueError) as exc:
            raise AuthenticationError("invalid or expired token") from exc
