from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from relwatch.domain.errors import AuthenticationError
from relwatch.domain.models import User
from relwatch.services.auth import AuthService, require_admin
from relwatch.services.passwords import hash_password, verify_password
from relwatch.services.tokens import TokenService
from relwatch.storage.repositories import UserRepository


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_auth_service(request: Request, session: SessionDep) -> AuthService:
    settings = request.app.state.settings
    return AuthService(
        UserRepository(session),
        session,
        TokenService(settings.jwt_secret.get_secret_value()),
        hash_password=hash_password,
        verify_password=verify_password,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]

bearer = HTTPBearer(auto_error=False, description="JWT з POST /api/v1/auth/login")


def get_current_user(
    auth: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise AuthenticationError("missing bearer token")
    return auth.authenticate(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_admin(user: CurrentUser) -> User:
    return require_admin(user)


CurrentAdmin = Annotated[User, Depends(get_current_admin)]
