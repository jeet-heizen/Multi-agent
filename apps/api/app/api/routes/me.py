from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.secrets import SecretKeyItem, SecretUpsertRequest
from app.schemas.user import UserPublic
from app.services.secrets_service import delete_secret, list_secrets, upsert_secret

router = APIRouter()


@router.get("", response_model=UserPublic)
async def get_me(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic(
        id=current_user.id,
        email=current_user.email,
        plan=getattr(current_user, "plan", None) or "free",
        credits=getattr(current_user, "credits", None) if getattr(current_user, "credits", None) is not None else 100,
        creditsResetAt=getattr(current_user, "creditsResetAt", None) or datetime.now(timezone.utc),
        createdAt=current_user.createdAt,
    )


@router.get("/secrets", response_model=list[SecretKeyItem])
async def get_secrets(current_user: User = Depends(get_current_user)) -> list[SecretKeyItem]:
    secrets = await list_secrets(user_id=current_user.id)
    return [SecretKeyItem(key=s.key, updatedAt=s.updatedAt) for s in secrets]


@router.post("/secrets", status_code=status.HTTP_204_NO_CONTENT)
async def upsert_secret_endpoint(
    payload: SecretUpsertRequest,
    current_user: User = Depends(get_current_user),
) -> None:
    await upsert_secret(user_id=current_user.id, key=payload.key, value=payload.value)


@router.delete("/secrets/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_secret_endpoint(key: str, current_user: User = Depends(get_current_user)) -> None:
    await delete_secret(user_id=current_user.id, key=key)

