from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from prisma.models import User

from app.api.deps import get_current_user
from pydantic import BaseModel

from app.schemas.pages import PageCreateRequest, PageDetailPublic, PageEditRequest, PagePublic, PageUpdateRequest
from app.services.page_service import PageError, delete_page, generate_page, generate_page_clarifications, get_page, list_pages, stream_page_edit, update_page_title

router = APIRouter()


class PageClarifyRequest(BaseModel):
    description: str


class PageClarifyQuestion(BaseModel):
    text: str
    options: list[str]


class PageClarifyResponse(BaseModel):
    questions: list[PageClarifyQuestion]


@router.post("/clarify", response_model=PageClarifyResponse)
async def post_page_clarify(
    payload: PageClarifyRequest,
    current_user: User = Depends(get_current_user),
) -> PageClarifyResponse:
    """Generate AI-tailored clarifying MCQ questions for a page/dashboard description."""
    questions = await generate_page_clarifications(
        user_id=current_user.id,
        description=payload.description,
    )
    return PageClarifyResponse(questions=[PageClarifyQuestion(**q) for q in questions])


@router.get("", response_model=list[PagePublic])
async def get_pages(current_user: User = Depends(get_current_user)) -> list[PagePublic]:
    return await list_pages(user_id=current_user.id)


@router.post("", response_model=PageDetailPublic, status_code=status.HTTP_201_CREATED)
async def post_page(
    payload: PageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> PageDetailPublic:
    try:
        return await generate_page(
            user_id=current_user.id,
            title=payload.title,
            description=payload.description,
        )
    except PageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/{page_id}", response_model=PageDetailPublic)
async def get_page_by_id(
    page_id: str,
    current_user: User = Depends(get_current_user),
) -> PageDetailPublic:
    page = await get_page(page_id=page_id, user_id=current_user.id)
    if page is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")
    return page


@router.patch("/{page_id}", response_model=PageDetailPublic)
async def patch_page(
    page_id: str,
    payload: PageUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> PageDetailPublic:
    if payload.title is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields to update")
    try:
        return await update_page_title(page_id=page_id, user_id=current_user.id, title=payload.title)
    except PageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_page_route(
    page_id: str,
    current_user: User = Depends(get_current_user),
) -> None:
    try:
        await delete_page(page_id=page_id, user_id=current_user.id)
    except PageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post("/{page_id}/edit")
async def edit_page_stream(
    page_id: str,
    payload: PageEditRequest,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    try:
        # Validate page exists and belongs to user before streaming
        page = await get_page(page_id=page_id, user_id=current_user.id)
        if page is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")
    except PageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    async def stream():
        try:
            async for token in stream_page_edit(
                page_id=page_id,
                user_id=current_user.id,
                instruction=payload.instruction,
            ):
                yield f"data: {token}\n\n"
        except PageError as exc:
            yield f"data: [ERROR]{exc}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
