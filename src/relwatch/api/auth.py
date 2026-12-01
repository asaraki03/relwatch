from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from relwatch.api.deps import AuthServiceDep, CurrentUser
from relwatch.domain.models import Role, User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320, examples=["user@example.com"])
    password: str = Field(min_length=8, max_length=128, examples=["correct-horse"])


class UserOut(BaseModel):
    id: int
    email: str
    role: Role

    @classmethod
    def from_domain(cls, user: User) -> "UserOut":
        assert user.id is not None
        return cls(id=user.id, email=user.email, role=user.role)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Зареєструвати користувача",
    responses={409: {"description": "Email вже зареєстровано"}},
)
def register(body: Credentials, auth: AuthServiceDep) -> UserOut:
    return UserOut.from_domain(auth.register(body.email, body.password))


@router.post(
    "/login",
    summary="Отримати JWT за email і паролем",
    responses={401: {"description": "Невірний email або пароль"}},
)
def login(body: Credentials, auth: AuthServiceDep) -> Token:
    return Token(access_token=auth.login(body.email, body.password))


@router.get("/me", summary="Поточний користувач", responses={401: {"description": "Немає токена"}})
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_domain(user)
