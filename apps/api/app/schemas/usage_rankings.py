from pydantic import BaseModel


class RankedItem(BaseModel):
    name: str
    count: int


class RankedIdItem(BaseModel):
    id: str
    name: str | None = None
    count: int


class UsageRankingsResponse(BaseModel):
    days: int
    tools: list[RankedItem]
    skills: list[RankedItem]
    workflows: list[RankedIdItem]
    cronJobs: list[RankedIdItem]
    subagents: list[RankedIdItem]
