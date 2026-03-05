from datetime import datetime

from pydantic import BaseModel, Field


class PageCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class PageEditRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)


class PageUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)


class PagePublic(BaseModel):
    id: str
    title: str
    description: str | None
    createdAt: datetime
    updatedAt: datetime


class PageDetailPublic(PagePublic):
    htmlContent: str
