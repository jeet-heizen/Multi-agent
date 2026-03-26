from datetime import datetime

from pydantic import BaseModel, EmailStr


class UserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    balance: float = 0.0  # USD balance (default 0 if not set)
    creditsResetAt: datetime
    username: str | None = None
    displayName: str | None = None
    avatarUrl: str | None = None
    timezone: str | None = None
    onboardingCompleted: bool = False
    onboardingStep: int = 0
    createdAt: datetime


class UserProfileUpdateRequest(BaseModel):
    username: str | None = None
    displayName: str | None = None
    timezone: str | None = None


class AdminUserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    balance: float = 0.0  # USD balance (default 0 if not set)
    creditsResetAt: datetime
    createdAt: datetime


class AdminUserUpdateRequest(BaseModel):
    plan: str | None = None
    balance: float | None = None  # USD amount
