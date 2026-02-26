from datetime import datetime

from pydantic import BaseModel, Field


class SecretUpsertRequest(BaseModel):
    key: str = Field(min_length=1, max_length=200, pattern=r"^[A-Z0-9_]+$")
    value: str = Field(min_length=1, max_length=8000)


class SecretKeyItem(BaseModel):
    key: str
    updatedAt: datetime

