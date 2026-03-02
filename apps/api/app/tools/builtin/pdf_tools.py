from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import httpx
from pydantic import BaseModel, Field

from app.tools.types import ToolContext

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None  # type: ignore[assignment]


class PdfExtractInput(BaseModel):
    url: str | None = Field(default=None, max_length=2000, description="HTTP URL to a PDF file.")
    path: str | None = Field(default=None, max_length=500, description="Path to PDF in sandbox workspace (relative to /workspace).")
    pages: list[int] | None = Field(default=None, description="Optional list of 1-based page numbers to extract (default: all).")


def _extract_from_bytes(data: bytes, pages: list[int] | None) -> dict[str, object]:
    if fitz is None:
        return {"error": "PyMuPDF (pymupdf) is not installed.", "text": "", "pageCount": 0, "pages": []}
    doc = fitz.open(stream=data, filetype="pdf")
    page_count = len(doc)
    if pages:
        indices = [p - 1 for p in pages if 1 <= p <= page_count]
    else:
        indices = list(range(page_count))
    result_pages: list[dict[str, object]] = []
    full_text: list[str] = []
    for i in indices:
        page = doc.load_page(i)
        text = page.get_text()
        result_pages.append({"page": i + 1, "text": text})
        full_text.append(text)
    doc.close()
    return {"text": "\n\n".join(full_text), "pageCount": page_count, "pages": result_pages}


@dataclass(frozen=True)
class PdfExtractTool:
    name: str = "pdf_extract"
    description: str = (
        "Extract text from a PDF. Provide either url (HTTP URL to PDF) or path (file in sandbox /workspace). "
        "Optionally specify pages (1-based) to extract only those pages."
    )
    input_model: type[BaseModel] = PdfExtractInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(PdfExtractInput, payload)
        if (p.url and p.path) or (not p.url and not p.path):
            return {"error": "Provide exactly one of url or path.", "text": "", "pageCount": 0, "pages": []}

        if p.url:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(p.url)
                resp.raise_for_status()
                data = resp.content
        else:
            import base64 as b64_mod
            from app.services.sandbox_service import ensure_sandbox, exec_in_sandbox
            await ensure_sandbox(ctx.user_id)
            full_path = f"/workspace/{p.path.lstrip('/')}" if not p.path.startswith("/workspace") else p.path
            b64_result = await exec_in_sandbox(ctx.user_id, f"base64 -w0 -- '{full_path}'", timeout=60)
            if b64_result.get("exitCode") != 0 or not b64_result.get("stdout"):
                return {"error": b64_result.get("stderr", "Failed to read PDF from sandbox."), "text": "", "pageCount": 0, "pages": []}
            data = b64_mod.b64decode(b64_result.get("stdout", ""))

        return _extract_from_bytes(data, p.pages)
