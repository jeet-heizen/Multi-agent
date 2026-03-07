from fastapi import APIRouter, Depends, HTTPException, status
from prisma.models import User

from app.api.deps import get_current_user
from app.db.client import prisma
from app.schemas.bucket import TodoCreateRequest, TodoPublic, TodoUpdateRequest

router = APIRouter()


@router.get("", response_model=list[TodoPublic])
async def list_todos(
    completed: bool | None = None,
    current_user: User = Depends(get_current_user),
) -> list[TodoPublic]:
    where: dict = {"userId": current_user.id}
    if completed is not None:
        where["completed"] = completed

    todos = await prisma.todo.find_many(where=where, order={"createdAt": "desc"})
    return [
        TodoPublic(
            id=t.id,
            title=t.title,
            description=t.description,
            completed=t.completed,
            priority=t.priority,
            dueDate=t.dueDate,
            createdAt=t.createdAt,
            updatedAt=t.updatedAt,
        )
        for t in todos
    ]


@router.post("", response_model=TodoPublic, status_code=status.HTTP_201_CREATED)
async def create_todo(
    payload: TodoCreateRequest,
    current_user: User = Depends(get_current_user),
) -> TodoPublic:
    data: dict = {
        "userId": current_user.id,
        "title": payload.title,
        "priority": payload.priority,
    }
    if payload.description is not None:
        data["description"] = payload.description
    if payload.dueDate is not None:
        data["dueDate"] = payload.dueDate

    todo = await prisma.todo.create(data=data)
    return TodoPublic(
        id=todo.id,
        title=todo.title,
        description=todo.description,
        completed=todo.completed,
        priority=todo.priority,
        dueDate=todo.dueDate,
        createdAt=todo.createdAt,
        updatedAt=todo.updatedAt,
    )


@router.patch("/{todo_id}", response_model=TodoPublic)
async def update_todo(
    todo_id: str,
    payload: TodoUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> TodoPublic:
    todo = await prisma.todo.find_unique(where={"id": todo_id})
    if todo is None or todo.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")

    data: dict = {}
    if payload.title is not None:
        data["title"] = payload.title
    if payload.description is not None:
        data["description"] = payload.description
    if payload.completed is not None:
        data["completed"] = payload.completed
    if payload.priority is not None:
        data["priority"] = payload.priority
    if payload.dueDate is not None:
        data["dueDate"] = payload.dueDate

    updated = await prisma.todo.update(where={"id": todo_id}, data=data)
    return TodoPublic(
        id=updated.id,
        title=updated.title,
        description=updated.description,
        completed=updated.completed,
        priority=updated.priority,
        dueDate=updated.dueDate,
        createdAt=updated.createdAt,
        updatedAt=updated.updatedAt,
    )


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(
    todo_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    todo = await prisma.todo.find_unique(where={"id": todo_id})
    if todo is None or todo.userId != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Todo not found")

    await prisma.todo.delete(where={"id": todo_id})
