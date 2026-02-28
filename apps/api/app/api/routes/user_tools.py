from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.user_tool import UserToolCreateRequest, UserToolPublic, UserToolUpdateRequest
from app.services.user_tool_service import (
    UserToolError,
    create_user_tool,
    delete_user_tool,
    get_user_tool,
    list_user_tools,
    update_user_tool,
)


def _to_public(t) -> UserToolPublic:
    return UserToolPublic(
        id=t.id,
        name=t.name,
        description=t.description,
        parametersSchema=t.parametersSchema or {},
        implementationType=t.implementationType,
        webhookUrl=t.webhookUrl,
        webhookMethod=t.webhookMethod,
        webhookHeaders=t.webhookHeaders if t.webhookHeaders is not None else None,
        scriptBody=t.scriptBody,
        scriptLanguage=t.scriptLanguage,
        createdAt=t.createdAt,
        updatedAt=t.updatedAt,
    )


router = APIRouter()


@router.get("", response_model=list[UserToolPublic])
async def list_user_tools_route(
    current_user: User = Depends(get_current_user),
) -> list[UserToolPublic]:
    tools = await list_user_tools(user_id=current_user.id)
    return [_to_public(t) for t in tools]


@router.post("", response_model=UserToolPublic, status_code=status.HTTP_201_CREATED)
async def create_user_tool_route(
    payload: UserToolCreateRequest,
    current_user: User = Depends(get_current_user),
) -> UserToolPublic:
    try:
        tool = await create_user_tool(
            user_id=current_user.id,
            name=payload.name,
            description=payload.description,
            parameters_schema=payload.parametersSchema,
            implementation_type=payload.implementationType,
            webhook_url=payload.webhookUrl,
            webhook_method=payload.webhookMethod,
            webhook_headers=payload.webhookHeaders,
            script_body=payload.scriptBody,
            script_language=payload.scriptLanguage,
        )
    except UserToolError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return _to_public(tool)


@router.get("/{tool_id}", response_model=UserToolPublic)
async def get_user_tool_route(
    tool_id: str,
    current_user: User = Depends(get_current_user),
) -> UserToolPublic:
    tool = await get_user_tool(user_id=current_user.id, tool_id=tool_id)
    if tool is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tool not found")
    return _to_public(tool)


@router.patch("/{tool_id}", response_model=UserToolPublic)
async def update_user_tool_route(
    tool_id: str,
    payload: UserToolUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> UserToolPublic:
    try:
        tool = await update_user_tool(
            user_id=current_user.id,
            tool_id=tool_id,
            name=payload.name,
            description=payload.description,
            parameters_schema=payload.parametersSchema,
            implementation_type=payload.implementationType,
            webhook_url=payload.webhookUrl,
            webhook_method=payload.webhookMethod,
            webhook_headers=payload.webhookHeaders,
            script_body=payload.scriptBody,
            script_language=payload.scriptLanguage,
        )
    except UserToolError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    if tool is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tool not found")
    return _to_public(tool)


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user_tool_route(
    tool_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    deleted = await delete_user_tool(user_id=current_user.id, tool_id=tool_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tool not found")
