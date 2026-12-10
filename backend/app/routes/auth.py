from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.database import (
    HistoryDatabaseError,
    UserAlreadyExistsError,
    create_user,
    get_user_by_email,
)
from app.services.auth_service import (
    AuthConfigError,
    AuthValidationError,
    create_access_token,
    get_current_user,
    hash_password,
    normalize_email,
    sanitize_full_name,
    validate_password,
    verify_dummy_password,
    verify_password,
)
from app.utils.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UserProfileResponse(BaseModel):
    id: str
    email: str
    full_name: str | None = None
    created_at: str


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfileResponse


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user account and issue a bearer token",
)
async def register(request: Request, payload: RegisterRequest) -> AuthTokenResponse:
    enforce_rate_limit(request, scope="auth")
    try:
        email = normalize_email(payload.email)
        password = validate_password(payload.password)
        full_name = sanitize_full_name(payload.full_name)
    except AuthValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    password_hash = await run_in_threadpool(hash_password, password)
    try:
        user = await run_in_threadpool(
            create_user,
            email=email,
            password_hash=password_hash,
            full_name=full_name,
        )
    except UserAlreadyExistsError as exc:
        raise HTTPException(
            status_code=409,
            detail="An account with this email address already exists.",
        ) from exc
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to create user account.") from exc

    try:
        token, expires_in = create_access_token(
            user_id=user["id"],
            email=user["email"],
            full_name=user["full_name"],
        )
    except AuthConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return AuthTokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserProfileResponse(**user),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate with email and password and receive a bearer token",
)
async def login(request: Request, payload: LoginRequest) -> AuthTokenResponse:
    enforce_rate_limit(request, scope="auth")
    try:
        email = normalize_email(payload.email)
    except AuthValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not payload.password:
        raise HTTPException(status_code=422, detail="Password is required.")

    try:
        user_record = await run_in_threadpool(get_user_by_email, email)
    except HistoryDatabaseError as exc:
        raise HTTPException(status_code=500, detail="Unable to verify user credentials.") from exc

    if user_record is None:
        await run_in_threadpool(verify_dummy_password, payload.password)
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    valid = await run_in_threadpool(verify_password, payload.password, user_record["password_hash"])
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    try:
        token, expires_in = create_access_token(
            user_id=user_record["id"],
            email=user_record["email"],
            full_name=user_record["full_name"],
        )
    except AuthConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return AuthTokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserProfileResponse(
            id=user_record["id"],
            email=user_record["email"],
            full_name=user_record["full_name"],
            created_at=user_record["created_at"],
        ),
    )


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Return the currently authenticated user profile",
)
async def get_me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse(**current_user)
