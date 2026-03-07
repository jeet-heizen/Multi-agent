from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast

from pydantic import BaseModel, Field

from app.db.client import prisma
from app.tools.types import ToolContext


# ═══════════════════════════════════════════════════════════════════════
# Todo tools
# ═══════════════════════════════════════════════════════════════════════


class TodoCreateInput(BaseModel):
    title: str = Field(min_length=1, max_length=500, description="Title of the todo item.")
    description: str | None = Field(default=None, description="Optional description.")
    priority: str = Field(
        default="medium",
        pattern="^(low|medium|high)$",
        description="Priority: low, medium, or high.",
    )
    due_date: str | None = Field(default=None, description="Optional due date in ISO 8601 format.")


@dataclass(frozen=True)
class TodoCreateTool:
    name: str = "todo_create"
    description: str = "Create a new todo item with a title, optional description, priority (low/medium/high), and optional due date."
    input_model: type[BaseModel] = TodoCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TodoCreateInput, payload)
        data: dict = {
            "userId": ctx.user_id,
            "title": p.title,
            "priority": p.priority,
        }
        if p.description is not None:
            data["description"] = p.description
        if p.due_date is not None:
            try:
                data["dueDate"] = datetime.fromisoformat(p.due_date)
            except ValueError:
                return {"error": f"Invalid date format: {p.due_date}"}

        todo = await prisma.todo.create(data=data)
        return {
            "id": todo.id,
            "title": todo.title,
            "description": todo.description,
            "completed": todo.completed,
            "priority": todo.priority,
            "dueDate": todo.dueDate.isoformat() if todo.dueDate else None,
            "message": f"Todo '{todo.title}' created successfully.",
        }


# -----------------------------------------------------------------------

class TodoListInput(BaseModel):
    completed: bool | None = Field(default=None, description="Filter by completion status. Omit to list all.")


@dataclass(frozen=True)
class TodoListTool:
    name: str = "todo_list"
    description: str = "List all todo items for the current user, optionally filtered by completion status."
    input_model: type[BaseModel] = TodoListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TodoListInput, payload)
        where: dict = {"userId": ctx.user_id}
        if p.completed is not None:
            where["completed"] = p.completed

        todos = await prisma.todo.find_many(where=where, order={"createdAt": "desc"})
        return {
            "todos": [
                {
                    "id": t.id,
                    "title": t.title,
                    "description": t.description,
                    "completed": t.completed,
                    "priority": t.priority,
                    "dueDate": t.dueDate.isoformat() if t.dueDate else None,
                }
                for t in todos
            ]
        }


# -----------------------------------------------------------------------

class TodoUpdateInput(BaseModel):
    todo_id: str = Field(min_length=1, description="The ID of the todo to update.")
    title: str | None = Field(default=None, min_length=1, max_length=500, description="New title.")
    description: str | None = Field(default=None, description="New description.")
    completed: bool | None = Field(default=None, description="Mark as completed or not.")
    priority: str | None = Field(default=None, pattern="^(low|medium|high)$", description="New priority.")
    due_date: str | None = Field(default=None, description="New due date in ISO 8601 format, or empty to clear.")


@dataclass(frozen=True)
class TodoUpdateTool:
    name: str = "todo_update"
    description: str = "Update an existing todo item. Provide the todo_id and any fields to change."
    input_model: type[BaseModel] = TodoUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TodoUpdateInput, payload)
        todo = await prisma.todo.find_unique(where={"id": p.todo_id})
        if todo is None or todo.userId != ctx.user_id:
            return {"error": "Todo not found"}

        data: dict = {}
        if p.title is not None:
            data["title"] = p.title
        if p.description is not None:
            data["description"] = p.description
        if p.completed is not None:
            data["completed"] = p.completed
        if p.priority is not None:
            data["priority"] = p.priority
        if p.due_date is not None:
            if p.due_date == "":
                data["dueDate"] = None
            else:
                try:
                    data["dueDate"] = datetime.fromisoformat(p.due_date)
                except ValueError:
                    return {"error": f"Invalid date format: {p.due_date}"}

        if not data:
            return {"error": "No fields to update"}

        updated = await prisma.todo.update(where={"id": p.todo_id}, data=data)
        return {
            "id": updated.id,
            "title": updated.title,
            "description": updated.description,
            "completed": updated.completed,
            "priority": updated.priority,
            "dueDate": updated.dueDate.isoformat() if updated.dueDate else None,
            "message": f"Todo '{updated.title}' updated successfully.",
        }


# -----------------------------------------------------------------------

class TodoDeleteInput(BaseModel):
    todo_id: str = Field(min_length=1, description="The ID of the todo to delete.")


@dataclass(frozen=True)
class TodoDeleteTool:
    name: str = "todo_delete"
    description: str = "Delete a todo item by its ID."
    input_model: type[BaseModel] = TodoDeleteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TodoDeleteInput, payload)
        todo = await prisma.todo.find_unique(where={"id": p.todo_id})
        if todo is None or todo.userId != ctx.user_id:
            return {"error": "Todo not found"}

        await prisma.todo.delete(where={"id": p.todo_id})
        return {"message": f"Todo '{todo.title}' deleted successfully."}


# ═══════════════════════════════════════════════════════════════════════
# Note tools
# ═══════════════════════════════════════════════════════════════════════


class NoteCreateInput(BaseModel):
    title: str = Field(min_length=1, max_length=500, description="Title of the note.")
    content: str = Field(min_length=1, description="Content of the note.")


@dataclass(frozen=True)
class NoteCreateTool:
    name: str = "note_create"
    description: str = "Create a new note with a title and content."
    input_model: type[BaseModel] = NoteCreateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(NoteCreateInput, payload)
        note = await prisma.note.create(
            data={"userId": ctx.user_id, "title": p.title, "content": p.content}
        )
        return {
            "id": note.id,
            "title": note.title,
            "content": note.content,
            "message": f"Note '{note.title}' created successfully.",
        }


# -----------------------------------------------------------------------

class NoteListInput(BaseModel):
    pass


@dataclass(frozen=True)
class NoteListTool:
    name: str = "note_list"
    description: str = "List all notes for the current user."
    input_model: type[BaseModel] = NoteListInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        notes = await prisma.note.find_many(
            where={"userId": ctx.user_id}, order={"createdAt": "desc"}
        )
        return {
            "notes": [
                {"id": n.id, "title": n.title, "content": n.content}
                for n in notes
            ]
        }


# -----------------------------------------------------------------------

class NoteUpdateInput(BaseModel):
    note_id: str = Field(min_length=1, description="The ID of the note to update.")
    title: str | None = Field(default=None, min_length=1, max_length=500, description="New title.")
    content: str | None = Field(default=None, description="New content.")


@dataclass(frozen=True)
class NoteUpdateTool:
    name: str = "note_update"
    description: str = "Update an existing note. Provide the note_id and any fields to change."
    input_model: type[BaseModel] = NoteUpdateInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(NoteUpdateInput, payload)
        note = await prisma.note.find_unique(where={"id": p.note_id})
        if note is None or note.userId != ctx.user_id:
            return {"error": "Note not found"}

        data: dict = {}
        if p.title is not None:
            data["title"] = p.title
        if p.content is not None:
            data["content"] = p.content

        if not data:
            return {"error": "No fields to update"}

        updated = await prisma.note.update(where={"id": p.note_id}, data=data)
        return {
            "id": updated.id,
            "title": updated.title,
            "content": updated.content,
            "message": f"Note '{updated.title}' updated successfully.",
        }


# -----------------------------------------------------------------------

class NoteDeleteInput(BaseModel):
    note_id: str = Field(min_length=1, description="The ID of the note to delete.")


@dataclass(frozen=True)
class NoteDeleteTool:
    name: str = "note_delete"
    description: str = "Delete a note by its ID."
    input_model: type[BaseModel] = NoteDeleteInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(NoteDeleteInput, payload)
        note = await prisma.note.find_unique(where={"id": p.note_id})
        if note is None or note.userId != ctx.user_id:
            return {"error": "Note not found"}

        await prisma.note.delete(where={"id": p.note_id})
        return {"message": f"Note '{note.title}' deleted successfully."}
