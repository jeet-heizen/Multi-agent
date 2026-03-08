"""Tool for agents to ask structured clarifying questions with MCQ options."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, Field

from app.tools.types import ToolContext

LETTERS = "ABCDEFGHIJ"

# Pattern to strip leading letter prefixes LLMs sometimes add: "A) ", "A. ", "a) "
_LETTER_PREFIX_RE = re.compile(r"^[A-Ja-j][).]\s*")


class ClarifyQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="The question to ask.")
    options: list[str] = Field(
        min_length=2,
        max_length=6,
        description="Answer options — plain text only, do NOT include letter prefixes like 'A)'. The last option should be 'Other' for open-ended input.",
    )


class RequestClarificationInput(BaseModel):
    questions: list[ClarifyQuestion] = Field(
        min_length=1,
        max_length=3,
        description="List of 1–3 clarifying questions with lettered options.",
    )
    preamble: str | None = Field(
        default=None,
        max_length=300,
        description="Optional short sentence before the questions (e.g. 'Just a couple of quick questions:').",
    )


@dataclass(frozen=True)
class RequestClarificationTool:
    name: str = "request_clarification"
    description: str = (
        "Ask the user 1–3 structured clarifying questions with multiple-choice options. "
        "Use this BEFORE building a workflow or page when key details are missing. "
        "Each question gets lettered options (A, B, C…) the user can reply with. "
        "Always include 'Other' as the last option so the user can type a custom answer. "
        "Call this once with all your questions — do not call it multiple times."
    )
    input_model: type[BaseModel] = RequestClarificationInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(RequestClarificationInput, payload)

        lines: list[str] = []
        if p.preamble:
            lines.append(p.preamble)
            lines.append("")

        for qi, q in enumerate(p.questions, start=1):
            prefix = f"**{qi}.** " if len(p.questions) > 1 else ""
            lines.append(f"{prefix}{q.question}")
            for oi, opt in enumerate(q.options):
                letter = LETTERS[oi] if oi < len(LETTERS) else str(oi + 1)
                # Strip any letter prefix the LLM may have included (e.g. "A) ...")
                clean_opt = _LETTER_PREFIX_RE.sub("", opt).strip()
                lines.append(f"  **{letter})** {clean_opt}")
            lines.append("")

        lines.append("_Reply with the letter(s) or type your own answer._")

        return {
            "formatted_questions": "\n".join(lines),
            "question_count": len(p.questions),
            "status": "AWAITING_USER_INPUT",
            "next_action": (
                "STOP. Your response to the user MUST be exactly the `formatted_questions` text above — "
                "nothing else. Do NOT call any other tool. Do NOT build anything. "
                "Wait for the user to reply before proceeding."
            ),
        }
