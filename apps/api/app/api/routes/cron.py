from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.workflows import CronJobCreateRequest, CronJobPublic, CronJobToggleRequest
from app.services.cron_service import register_cron_job, unregister_cron_job, validate_cron_expression

router = APIRouter()


@router.get("", response_model=list[CronJobPublic])
async def list_cron_jobs(current_user: User = Depends(get_current_user)) -> list[CronJobPublic]:
    jobs = await prisma.cronjob.find_many(
        where={"userId": current_user.id},
        order={"createdAt": "desc"},
    )
    return [
        CronJobPublic(
            id=j.id,
            agentId=j.agentId,
            name=j.name,
            cronExpression=j.cronExpression,
            prompt=j.prompt,
            enabled=j.enabled,
            lastRunAt=j.lastRunAt,
            createdAt=j.createdAt,
            updatedAt=j.updatedAt,
        )
        for j in jobs
    ]


@router.post("", response_model=CronJobPublic, status_code=status.HTTP_201_CREATED)
async def create_cron_job(
    payload: CronJobCreateRequest,
    current_user: User = Depends(get_current_user),
) -> CronJobPublic:
    if not validate_cron_expression(payload.cronExpression):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cron expression")

    agent = await prisma.agent.find_unique(where={"id": payload.agentId})
    if agent is None or agent.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    job = await prisma.cronjob.create(
        data={
            "userId": current_user.id,
            "agentId": payload.agentId,
            "name": payload.name,
            "cronExpression": payload.cronExpression,
            "prompt": payload.prompt,
        }
    )
    await register_cron_job(job.id)
    return CronJobPublic(
        id=job.id,
        agentId=job.agentId,
        name=job.name,
        cronExpression=job.cronExpression,
        prompt=job.prompt,
        enabled=job.enabled,
        lastRunAt=job.lastRunAt,
        createdAt=job.createdAt,
        updatedAt=job.updatedAt,
    )


@router.patch("/{job_id}", response_model=CronJobPublic)
async def toggle_cron_job(
    job_id: str,
    payload: CronJobToggleRequest,
    current_user: User = Depends(get_current_user),
) -> CronJobPublic:
    job = await prisma.cronjob.find_unique(where={"id": job_id})
    if job is None or job.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cron job not found")

    updated = await prisma.cronjob.update(
        where={"id": job_id},
        data={"enabled": payload.enabled},
    )

    if payload.enabled:
        await register_cron_job(job_id)
    else:
        await unregister_cron_job(job_id)

    return CronJobPublic(
        id=updated.id,
        agentId=updated.agentId,
        name=updated.name,
        cronExpression=updated.cronExpression,
        prompt=updated.prompt,
        enabled=updated.enabled,
        lastRunAt=updated.lastRunAt,
        createdAt=updated.createdAt,
        updatedAt=updated.updatedAt,
    )


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cron_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    job = await prisma.cronjob.find_unique(where={"id": job_id})
    if job is None or job.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cron job not found")

    await unregister_cron_job(job_id)
    await prisma.cronjob.delete(where={"id": job_id})
