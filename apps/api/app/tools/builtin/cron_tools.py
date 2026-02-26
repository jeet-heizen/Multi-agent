from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.services.cron_service import register_cron_job, unregister_cron_job, validate_cron_expression
from app.tools.types import ToolContext


# ---------------------------------------------------------------------------
# Cron Create
# ---------------------------------------------------------------------------

class CronCreateInput(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="A short name for the cron job.")
    cron_expression: str = Field(
        min_length=1,
        max_length=100,
        description="Standard cron expression (5 fields: minute hour day month weekday). Example: '0 9 * * *' for daily at 9 AM.",
    )
    prompt: str = Field(
        min_length=1,
        max_length=5000,
        description="The prompt/instruction to execute on each run.",
    )


@dataclass(frozen=True)
class CronCreateTool:
    name: str = "cron_create"
    description: str = (
        "Create a scheduled cron job that runs a prompt on a recurring schedule. "
        "The cron expression follows standard 5-field format: minute hour day month weekday."
    )
    input_model: type[BaseModel] = CronCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CronCreateInput, payload)
        if not validate_cron_expression(p.cron_expression):
            return {"error": f"Invalid cron expression: {p.cron_expression}"}

        if ctx.agent_id is None:
            return {"error": "No agent context available"}

        job = await prisma.cronjob.create(
            data={
                "userId": ctx.user_id,
                "agentId": ctx.agent_id,
                "name": p.name,
                "cronExpression": p.cron_expression,
                "prompt": p.prompt,
            }
        )
        await register_cron_job(job.id)
        return {
            "id": job.id,
            "name": job.name,
            "cronExpression": job.cronExpression,
            "prompt": job.prompt,
            "enabled": job.enabled,
            "message": f"Cron job '{job.name}' created successfully.",
        }


# ---------------------------------------------------------------------------
# Cron List
# ---------------------------------------------------------------------------

class CronListInput(BaseModel):
    pass


@dataclass(frozen=True)
class CronListTool:
    name: str = "cron_list"
    description: str = "List all cron jobs for the current user."
    input_model: type[BaseModel] = CronListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        jobs = await prisma.cronjob.find_many(
            where={"userId": ctx.user_id},
            order={"createdAt": "desc"},
        )
        return {
            "jobs": [
                {
                    "id": j.id,
                    "name": j.name,
                    "cronExpression": j.cronExpression,
                    "prompt": j.prompt,
                    "enabled": j.enabled,
                    "lastRunAt": j.lastRunAt.isoformat() if j.lastRunAt else None,
                }
                for j in jobs
            ]
        }


# ---------------------------------------------------------------------------
# Cron Delete
# ---------------------------------------------------------------------------

class CronDeleteInput(BaseModel):
    job_id: str = Field(min_length=1, description="The ID of the cron job to delete.")


@dataclass(frozen=True)
class CronDeleteTool:
    name: str = "cron_delete"
    description: str = "Delete a cron job by its ID."
    input_model: type[BaseModel] = CronDeleteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CronDeleteInput, payload)
        job = await prisma.cronjob.find_unique(where={"id": p.job_id})
        if job is None or job.userId != ctx.user_id:
            return {"error": "Cron job not found"}

        await unregister_cron_job(job.id)
        await prisma.cronjob.delete(where={"id": p.job_id})
        return {"message": f"Cron job '{job.name}' deleted successfully."}
