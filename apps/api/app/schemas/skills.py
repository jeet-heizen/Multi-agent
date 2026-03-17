from typing import Literal

from pydantic import BaseModel

SkillLocation = Literal["bundled", "user"]
ScanStatus = Literal["clean", "suspicious", "malicious"]


class SkillPublic(BaseModel):
    name: str
    description: str
    location: SkillLocation
    enabled: bool
    eligible: bool
    ineligibilityReasons: list[str]
    userInvocable: bool
    disableModelInvocation: bool
    commandDispatch: str | None
    commandTool: str | None


class SkillInstructionsResponse(BaseModel):
    name: str
    body: str


class SkillResourceResponse(BaseModel):
    name: str
    path: str
    content: str


class ScanResultPublic(BaseModel):
    status: ScanStatus
    findings: list[str]
    scanner: str

