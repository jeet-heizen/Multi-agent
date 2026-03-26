import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.schemas.secrets import SecretKeyItem, SecretUpsertRequest
from app.schemas.user import UserProfileUpdateRequest, UserPublic
from app.services import calendar_service
from app.services.secrets_service import delete_secret, list_secrets, upsert_secret
from app.services.agent_prompt_cache_service import get_cache_info, rebuild_main_prompt_cache
from app.prompts import (
    CONTEXT_FILE_WHITELIST,
    load_all_context_files,
    save_context_file as _save_context_file,
)

router = APIRouter()


class AgentRoutingCacheInfo(BaseModel):
    builtAt: str | None
    agentCount: int | None


@router.get("", response_model=UserPublic)
async def get_me(current_user: User = Depends(get_current_user)) -> UserPublic:
    balance_value = getattr(current_user, "balance", None)
    return UserPublic(
        id=current_user.id,
        email=current_user.email,
        plan=getattr(current_user, "plan", None) or "free",
        balance=balance_value if balance_value is not None else 0.0,
        creditsResetAt=getattr(current_user, "creditsResetAt", None) or datetime.now(timezone.utc),
        username=getattr(current_user, "username", None),
        displayName=getattr(current_user, "displayName", None),
        avatarUrl=getattr(current_user, "avatarUrl", None),
        timezone=getattr(current_user, "timezone", None),
        onboardingCompleted=getattr(current_user, "onboardingCompleted", False) or False,
        onboardingStep=getattr(current_user, "onboardingStep", 0) or 0,
        createdAt=current_user.createdAt,
    )


@router.patch("", response_model=UserPublic)
async def update_me(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> UserPublic:
    kwargs = payload.model_dump(exclude_none=True)
    if kwargs:
        try:
            await calendar_service.update_user_profile(current_user.id, **kwargs)
        except ValueError as e:
            from fastapi import HTTPException

            raise HTTPException(status_code=400, detail=str(e))
        # Re-fetch user
        from app.services.user_service import get_user_by_id

        current_user = await get_user_by_id(user_id=current_user.id)
    balance_value = getattr(current_user, "balance", None)
    return UserPublic(
        id=current_user.id,
        email=current_user.email,
        plan=getattr(current_user, "plan", None) or "free",
        balance=balance_value if balance_value is not None else 0.0,
        creditsResetAt=getattr(current_user, "creditsResetAt", None) or datetime.now(timezone.utc),
        username=getattr(current_user, "username", None),
        displayName=getattr(current_user, "displayName", None),
        avatarUrl=getattr(current_user, "avatarUrl", None),
        timezone=getattr(current_user, "timezone", None),
        onboardingCompleted=getattr(current_user, "onboardingCompleted", False) or False,
        onboardingStep=getattr(current_user, "onboardingStep", 0) or 0,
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


@router.get("/agent-routing-cache", response_model=AgentRoutingCacheInfo)
async def get_agent_routing_cache_info(
    current_user: User = Depends(get_current_user),
) -> AgentRoutingCacheInfo:
    """Return metadata about the user's pre-built agent routing cache."""
    info = await get_cache_info(user_id=current_user.id)
    if info is None:
        return AgentRoutingCacheInfo(builtAt=None, agentCount=None)
    return AgentRoutingCacheInfo(
        builtAt=info.get("builtAt"),
        agentCount=info.get("agentCount"),
    )


@router.post("/agent-routing-cache/rebuild", response_model=AgentRoutingCacheInfo)
async def rebuild_agent_routing_cache(
    current_user: User = Depends(get_current_user),
) -> AgentRoutingCacheInfo:
    """Manually trigger a rebuild of the agent routing cache for the current user."""
    built_at = await rebuild_main_prompt_cache(user_id=current_user.id)
    info = await get_cache_info(user_id=current_user.id)
    return AgentRoutingCacheInfo(
        builtAt=built_at.isoformat(),
        agentCount=info.get("agentCount") if info else None,
    )


# ── Context Files ─────────────────────────────────────────────────────────────

_USER_MD_DEFAULT = """\
# About Me

## Identity
- **Name**: {{name}}
- **Email**: {{email}}
- **Timezone**: {{timezone}}
- **Role / Title**:
- **Company / Organization**:

## Background
<!-- Brief professional background and domain expertise -->

## Current Projects
<!-- What you're actively working on right now -->

## Goals
<!-- What you want AI assistance for -->
"""

_SOUL_MD_DEFAULT = """\
# Communication Style & Preferences

## Tone
<!-- e.g. direct, friendly, formal, casual, concise, detailed -->

## Response Format
<!-- e.g. prefer bullet points, prefer prose, always show code examples -->

## Expertise Level
<!-- What topics can the AI skip explaining vs. always explain? -->

## Values & Priorities
<!-- e.g. speed over perfection, privacy is important -->

## Things to Avoid
<!-- e.g. no disclaimers, don't repeat the question back -->
"""

_CONTEXT_DEFAULTS: dict[str, str] = {
    "user.md": _USER_MD_DEFAULT,
    "soul.md": _SOUL_MD_DEFAULT,
}


class ContextFileItem(BaseModel):
    filename: str
    content: str


class ContextFileSaveRequest(BaseModel):
    content: str


@router.get("/context-files", response_model=list[ContextFileItem])
async def get_context_files(
    current_user: User = Depends(get_current_user),
) -> list[ContextFileItem]:
    """Return all whitelisted context files. Missing files return their default template."""
    files = load_all_context_files(current_user.id)
    return [
        ContextFileItem(
            filename=fname,
            content=files.get(fname) or _CONTEXT_DEFAULTS[fname],
        )
        for fname in sorted(CONTEXT_FILE_WHITELIST)
    ]


@router.put("/context-files/{filename}", status_code=status.HTTP_204_NO_CONTENT)
async def save_context_file_endpoint(
    filename: str,
    payload: ContextFileSaveRequest,
    current_user: User = Depends(get_current_user),
) -> None:
    """Save a context file for the current user. Only whitelisted filenames are allowed."""
    from fastapi import HTTPException

    if filename not in CONTEXT_FILE_WHITELIST:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid filename. Allowed: {sorted(CONTEXT_FILE_WHITELIST)}",
        )
    _save_context_file(current_user.id, filename, payload.content)
