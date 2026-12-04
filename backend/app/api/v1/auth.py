from json import JSONDecodeError
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user, get_db
from app.core.security import create_access_token, verify_password
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = "$2b$12$ASHk1ya3q1jRcbmqjPo0Ge2GN16Oz2KhEFPn5/lrFHUZ7fmAmyvm2"


class LoginCredentials(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1)
    scope: Literal["configuration", "execution"] = "execution"


class IdentifyCredentials(BaseModel):
    email: str = Field(min_length=1, max_length=255)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    scope: Literal["configuration", "execution"]


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str | None
    is_active: bool


@router.post("/identify")
async def identify(payload: IdentifyCredentials, session: Annotated[AsyncSession, Depends(get_db)]):
    await session.scalar(select(User.id).where(User.email == payload.email.strip()))
    return JSONResponse({"next": "password"}, headers={"Cache-Control": "no-store"})


@router.post(
    "/login",
    response_model=TokenResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["email", "password"],
                        "properties": {
                            "email": {"type": "string"},
                            "password": {"type": "string", "format": "password"},
                            "scope": {"type": "string", "enum": ["configuration", "execution"], "default": "execution"},
                        },
                    }
                },
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "type": "object",
                        "required": ["username", "password"],
                        "properties": {
                            "username": {"type": "string"},
                            "password": {"type": "string", "format": "password"},
                        },
                    }
                },
            },
        }
    },
)
async def login(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        if content_type == "application/json":
            credentials = LoginCredentials.model_validate(await request.json())
        elif content_type in ("application/x-www-form-urlencoded", "multipart/form-data"):
            form = await request.form()
            credentials = LoginCredentials.model_validate(
                {"email": form.get("username") or form.get("email"), "password": form.get("password")}
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Unsupported content type"
            )
    except (JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
        raise HTTPException(
            status_code=422, detail="Invalid login data"
        ) from exc

    user = await session.scalar(select(User).where(User.email == credentials.email))
    password_valid = await run_in_threadpool(
        verify_password, credentials.password,
        user.hashed_password if user and user.hashed_password else _DUMMY_HASH,
    )
    if user is None or not user.is_active or not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(
        access_token=create_access_token(str(user.id), credentials.scope), scope=credentials.scope
    )


@router.get("/me", response_model=UserResponse)
async def me(user: Annotated[User, Depends(get_current_user)]) -> User:
    return user
