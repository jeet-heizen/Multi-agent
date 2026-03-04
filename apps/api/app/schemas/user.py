from datetime import datetime

from pydantic import BaseModel, EmailStr


class UserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    credits: int
    creditsResetAt: datetime
    createdAt: datetime


class AdminUserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    credits: int
    creditsResetAt: datetime
    createdAt: datetime


class AdminUserUpdateRequest(BaseModel):
    plan: str | None = None
    credits: int | None = None

