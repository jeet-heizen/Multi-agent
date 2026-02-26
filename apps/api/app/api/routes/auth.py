from fastapi import APIRouter, HTTPException, status

from app.schemas.auth import AuthResponse, LoginRequest, RefreshRequest, RegisterRequest, TokenPair
from app.schemas.user import UserPublic
from app.services.auth_service import AuthError, login_user, logout_refresh_token, refresh_tokens, register_user
from app.services.agent_service import ensure_main_agent
from app.services.user_service import get_user_by_email

router = APIRouter()


@router.post("/register", response_model=AuthResponse)
async def register(payload: RegisterRequest) -> AuthResponse:
    try:
        user = await register_user(email=payload.email, password=payload.password)
        await ensure_main_agent(user_id=user.id)
        tokens = await login_user(email=payload.email, password=payload.password)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return AuthResponse(
        user=UserPublic(id=user.id, email=user.email, createdAt=user.createdAt),
        tokens=TokenPair(accessToken=tokens.access_token, refreshToken=tokens.refresh_token),
    )


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest) -> AuthResponse:
    try:
        tokens = await login_user(email=payload.email, password=payload.password)
    except AuthError as exc:
        status_code = status.HTTP_401_UNAUTHORIZED
        if str(exc).startswith("Password too long"):
            status_code = status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=status_code, detail=str(exc))

    user = await get_user_by_email(email=payload.email)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    await ensure_main_agent(user_id=user.id)

    return AuthResponse(
        user=UserPublic(id=user.id, email=user.email, createdAt=user.createdAt),
        tokens=TokenPair(accessToken=tokens.access_token, refreshToken=tokens.refresh_token),
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh(payload: RefreshRequest) -> TokenPair:
    try:
        tokens = await refresh_tokens(refresh_token=payload.refreshToken)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
    return TokenPair(accessToken=tokens.access_token, refreshToken=tokens.refresh_token)


@router.post("/logout")
async def logout(payload: RefreshRequest) -> None:
    await logout_refresh_token(refresh_token=payload.refreshToken)

