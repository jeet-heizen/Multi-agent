from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

UserToolImplementationType = Literal["webhook", "script"]


def _coerce_implementation_type(value: str) -> UserToolImplementationType:
    if value == "webhook":
        return "webhook"
    if value == "script":
        return "script"
    raise ValueError("implementationType must be 'webhook' or 'script'")


class UserToolPublic(BaseModel):
    id: str
    name: str
    description: str
    parametersSchema: dict[str, Any]
    implementationType: UserToolImplementationType
    webhookUrl: str | None
    webhookMethod: str | None
    webhookHeaders: dict[str, str] | None
    scriptBody: str | None
    scriptLanguage: str | None
    createdAt: datetime
    updatedAt: datetime


class UserToolCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=1, max_length=1024)
    parametersSchema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}, "additionalProperties": True})
    implementationType: UserToolImplementationType
    webhookUrl: str | None = Field(default=None, max_length=2048)
    webhookMethod: str | None = Field(default="POST", max_length=10)
    webhookHeaders: dict[str, str] | None = Field(default=None, max_length=50)
    scriptBody: str | None = Field(default=None, max_length=50000)
    scriptLanguage: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def validate_implementation_fields(self) -> "UserToolCreateRequest":
        if self.implementationType == "webhook":
            if not self.webhookUrl or not self.webhookUrl.strip():
                raise ValueError("webhookUrl is required when implementationType is 'webhook'")
        if self.implementationType == "script":
            if not self.scriptBody or not self.scriptBody.strip():
                raise ValueError("scriptBody is required when implementationType is 'script'")
        return self


class UserToolUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    description: str | None = Field(default=None, min_length=1, max_length=1024)
    parametersSchema: dict[str, Any] | None = None
    implementationType: UserToolImplementationType | None = None
    webhookUrl: str | None = Field(default=None, max_length=2048)
    webhookMethod: str | None = Field(default=None, max_length=10)
    webhookHeaders: dict[str, str] | None = Field(default=None, max_length=50)
    scriptBody: str | None = Field(default=None, max_length=50000)
    scriptLanguage: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def validate_implementation_fields(self) -> "UserToolUpdateRequest":
        # Only validate when implementationType is being set
        if self.implementationType == "webhook":
            if self.webhookUrl is not None and not self.webhookUrl.strip():
                raise ValueError("webhookUrl cannot be empty when implementationType is 'webhook'")
        if self.implementationType == "script":
            if self.scriptBody is not None and not self.scriptBody.strip():
                raise ValueError("scriptBody cannot be empty when implementationType is 'script'")
        return self
