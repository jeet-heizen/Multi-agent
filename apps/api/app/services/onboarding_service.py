"""Onboarding service – AI questionnaire, calendar setup, workflow recommendations."""

from __future__ import annotations

import json
import logging
import random
import re
import string

from prisma import Json

from app.db.client import prisma
from app.services import calendar_service
from app.services.workflow_library.workflow_template_service import (
    create_workflow_from_template,
    list_workflow_templates,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Hardcoded first question
# ---------------------------------------------------------------------------

FIRST_QUESTION = {
    "question": "What best describes why you're here?",
    "options": [
        "Schedule & manage meetings",
        "Automate repetitive tasks",
        "Research & content creation",
        "Team collaboration & support",
        "All of the above",
    ],
}

# Static fallback follow-up questions keyed by first answer
_FALLBACK_QUESTIONS: dict[str, list[dict]] = {
    "Schedule & manage meetings": [
        {
            "question": "What type of meetings do you have most often?",
            "options": [
                "Sales & discovery calls",
                "Team standups & syncs",
                "Client consultations",
                "Interviews & recruiting",
                "Mixed / all types",
            ],
        },
        {
            "question": "How many meetings do you typically have per week?",
            "options": [
                "1-5 meetings",
                "5-15 meetings",
                "15-30 meetings",
                "30+ meetings",
            ],
        },
    ],
    "Automate repetitive tasks": [
        {
            "question": "Which tasks do you want to automate first?",
            "options": [
                "Email & communication follow-ups",
                "Data collection & reporting",
                "Social media & content posting",
                "Monitoring & alerting",
                "Document processing",
            ],
        },
        {
            "question": "How often do these tasks need to run?",
            "options": [
                "Multiple times a day",
                "Daily",
                "Weekly",
                "On-demand / when triggered",
            ],
        },
    ],
    "Research & content creation": [
        {
            "question": "What kind of content do you create?",
            "options": [
                "Blog posts & articles",
                "Social media content",
                "Research reports & analysis",
                "Newsletters & digests",
                "Mixed / all types",
            ],
        },
        {
            "question": "What topics do you focus on?",
            "options": [
                "Technology & AI",
                "Business & finance",
                "Marketing & growth",
                "Industry-specific research",
                "General / varies",
            ],
        },
    ],
    "Team collaboration & support": [
        {
            "question": "What's your team's biggest challenge?",
            "options": [
                "Managing customer queries",
                "Internal communication",
                "Lead management & outreach",
                "Project coordination",
                "Knowledge sharing",
            ],
        },
        {
            "question": "How large is your team?",
            "options": [
                "Just me",
                "2-5 people",
                "5-20 people",
                "20+ people",
            ],
        },
    ],
    "All of the above": [
        {
            "question": "Which area would you like to explore first?",
            "options": [
                "Set up my calendar & meetings",
                "Build automated workflows",
                "Start with research tools",
                "Organize team collaboration",
            ],
        },
        {
            "question": "What's your role?",
            "options": [
                "Founder / CEO",
                "Manager / team lead",
                "Individual contributor",
                "Freelancer / consultant",
                "Student / learning",
            ],
        },
    ],
}

# Max number of questionnaire questions
MAX_QUESTIONS = 3

# ---------------------------------------------------------------------------
# Category mapping for workflow recommendations
# ---------------------------------------------------------------------------

_ANSWER_TO_CATEGORIES: dict[str, list[str]] = {
    "Schedule & manage meetings": ["Productivity", "Automation"],
    "Automate repetitive tasks": ["Automation", "Monitoring", "Reporting"],
    "Research & content creation": ["Research", "Content"],
    "Team collaboration & support": ["Support", "Sales", "Productivity"],
    "All of the above": ["Automation", "Research", "Content", "Productivity", "Reporting"],
}

# Tools that require Google OAuth
_GOOGLE_REQUIRED_TOOLS = {"send_email_from_app", "gmail_send_email", "gmail_list_emails", "gmail_label_emails"}


# ---------------------------------------------------------------------------
# Question generation
# ---------------------------------------------------------------------------


async def generate_next_question(
    question_index: int,
    previous_answers: dict[str, str],
) -> dict | None:
    """Return the next question dict or None if all questions have been asked."""
    if question_index == 0:
        return FIRST_QUESTION

    if question_index >= MAX_QUESTIONS:
        return None

    # Try AI-generated follow-up, fall back to static
    try:
        return await _ai_generate_question(question_index, previous_answers)
    except Exception:
        logger.warning("AI question generation failed, using fallback", exc_info=True)
        return _static_fallback_question(question_index, previous_answers)


def _static_fallback_question(
    question_index: int,
    previous_answers: dict[str, str],
) -> dict | None:
    first_answer = previous_answers.get("0", "")
    fallbacks = _FALLBACK_QUESTIONS.get(first_answer, _FALLBACK_QUESTIONS["All of the above"])
    idx = question_index - 1  # fallbacks are 0-indexed for questions 2 and 3
    if idx < len(fallbacks):
        return fallbacks[idx]
    return None


async def _ai_generate_question(
    question_index: int,
    previous_answers: dict[str, str],
) -> dict | None:
    from app.llm.openai_adapter import OpenAIAdapter

    llm = OpenAIAdapter()

    answers_summary = "\n".join(
        f"- Question {int(k) + 1}: {v}" for k, v in sorted(previous_answers.items())
    )

    system_prompt = (
        "You are an onboarding assistant for an AI-powered multi-agent platform. "
        "Based on the user's previous answers, generate the next onboarding question "
        "to better understand their needs. The question should help recommend features.\n\n"
        "Return ONLY valid JSON with this exact structure:\n"
        '{"question": "Your question here?", "options": ["Option 1", "Option 2", "Option 3", "Option 4"]}\n\n'
        "Rules:\n"
        "- Provide 3-5 options\n"
        "- Keep the question concise and friendly\n"
        "- Make options mutually exclusive and clear\n"
        "- Do not repeat previous questions\n"
    )

    user_msg = f"The user's previous answers:\n{answers_summary}\n\nGenerate question #{question_index + 1}."

    result = await llm.chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_msg},
        ],
        tools=None,
    )

    content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not content:
        return None

    # Extract JSON from response (may be wrapped in markdown code blocks)
    json_match = re.search(r"\{[^{}]*\}", content, re.DOTALL)
    if not json_match:
        return None

    parsed = json.loads(json_match.group())
    if "question" in parsed and "options" in parsed and isinstance(parsed["options"], list):
        return {"question": parsed["question"], "options": parsed["options"]}

    return None


# ---------------------------------------------------------------------------
# Calendar setup
# ---------------------------------------------------------------------------


async def check_google_connected(user_id: str) -> bool:
    """Check if the user has connected their Google account."""
    token = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    return token is not None


async def create_onboarding_meeting_links(user_id: str) -> dict:
    """Create 3 default event types and return their public booking URLs."""
    user = await prisma.user.find_unique(where={"id": user_id})
    if user is None:
        raise ValueError("User not found")

    # Ensure username exists
    username = user.username
    if not username:
        username = await _generate_username(user.email)
        await prisma.user.update(
            where={"id": user_id},
            data={"username": username},
        )

    # Check if user already has event types (idempotent)
    existing = await prisma.eventtype.find_many(where={"userId": user_id})
    if existing:
        event_types = []
        for et in existing:
            event_types.append({
                "title": et.title,
                "slug": et.slug,
                "durationMinutes": et.durationMinutes,
                "bookingUrl": f"/cal/{username}/{et.slug}",
            })
        return {"username": username, "eventTypes": event_types}

    # Create default availability
    await calendar_service.ensure_default_availability(user_id)

    # Create 3 event types
    meeting_configs = [
        {"title": "Quick Chat", "slug": "quick-chat", "durationMinutes": 15},
        {"title": "Standard Meeting", "slug": "standard-meeting", "durationMinutes": 30},
        {"title": "Deep Dive", "slug": "deep-dive", "durationMinutes": 45},
    ]

    event_types = []
    existing_slugs = {et.slug for et in await prisma.eventtype.find_many(where={"userId": user_id})}
    for cfg in meeting_configs:
        if cfg["slug"] in existing_slugs:
            continue
        et = await calendar_service.create_event_type(
            user_id,
            title=cfg["title"],
            slug=cfg["slug"],
            durationMinutes=cfg["durationMinutes"],
            location="video",
        )
        event_types.append({
            "title": et.title,
            "slug": et.slug,
            "durationMinutes": et.durationMinutes,
            "bookingUrl": f"/cal/{username}/{et.slug}",
        })

    return {"username": username, "eventTypes": event_types}


async def _generate_username(email: str) -> str:
    """Derive a username from email, ensuring uniqueness."""
    base = email.split("@")[0]
    # Clean to alphanumeric and hyphens
    base = re.sub(r"[^a-zA-Z0-9-]", "", base).lower()
    if not base:
        base = "user"

    candidate = base
    existing = await prisma.user.find_first(where={"username": candidate})
    if not existing:
        return candidate

    # Append random digits until unique
    for _ in range(10):
        suffix = "".join(random.choices(string.digits, k=4))
        candidate = f"{base}-{suffix}"
        existing = await prisma.user.find_first(where={"username": candidate})
        if not existing:
            return candidate

    # Last resort
    return f"{base}-{''.join(random.choices(string.ascii_lowercase + string.digits, k=6))}"


# ---------------------------------------------------------------------------
# Workflow recommendations
# ---------------------------------------------------------------------------


def _requires_google(graph: dict | str | None) -> bool:
    """Check if a workflow template graph uses tools that need Google OAuth."""
    if graph is None:
        return False
    if isinstance(graph, str):
        try:
            graph = json.loads(graph)
        except (json.JSONDecodeError, TypeError):
            return False
    if not isinstance(graph, dict):
        return False

    for node in graph.get("nodes", []):
        data = node.get("data", {})
        tool_name = data.get("toolName", "")
        if tool_name in _GOOGLE_REQUIRED_TOOLS:
            return True
    return False


async def recommend_workflows(onboarding_answers: dict | None) -> list[dict]:
    """Return recommended workflow templates based on questionnaire answers."""
    templates = await list_workflow_templates()

    # Determine target categories from first answer
    first_answer = ""
    if onboarding_answers:
        first_answer = onboarding_answers.get("0", "")

    target_categories = _ANSWER_TO_CATEGORIES.get(
        first_answer,
        _ANSWER_TO_CATEGORIES["All of the above"],
    )

    # Score and sort templates by category match
    scored = []
    for t in templates:
        category = t.category or ""
        score = 0
        if category in target_categories:
            score = len(target_categories) - target_categories.index(category)
        scored.append((score, t))

    scored.sort(key=lambda x: (-x[0], x[1].name))

    # Return top 6 (more than needed so frontend can cycle through on skip)
    results = []
    for _, t in scored[:6]:
        graph = t.graph
        if isinstance(graph, str):
            try:
                graph = json.loads(graph)
            except (json.JSONDecodeError, TypeError):
                graph = {}
        results.append({
            "id": t.id,
            "name": t.name,
            "description": t.description or "",
            "category": t.category or "",
            "requiresGoogle": _requires_google(graph),
        })

    return results


# ---------------------------------------------------------------------------
# Step management
# ---------------------------------------------------------------------------


async def update_onboarding_step(
    user_id: str,
    step: int,
    answers: dict | None = None,
) -> None:
    """Persist onboarding progress."""
    data: dict = {"onboardingStep": step}
    if answers is not None:
        data["onboardingAnswers"] = Json(answers)
    await prisma.user.update(where={"id": user_id}, data=data)


async def complete_onboarding(user_id: str) -> None:
    """Mark onboarding as complete."""
    await prisma.user.update(
        where={"id": user_id},
        data={"onboardingCompleted": True, "onboardingStep": 4},
    )


async def get_onboarding_status(user_id: str) -> dict:
    """Return current onboarding state for the user."""
    user = await prisma.user.find_unique(where={"id": user_id})
    if user is None:
        raise ValueError("User not found")

    answers = getattr(user, "onboardingAnswers", None)
    if isinstance(answers, str):
        try:
            answers = json.loads(answers)
        except (json.JSONDecodeError, TypeError):
            answers = {}

    return {
        "step": getattr(user, "onboardingStep", 0) or 0,
        "answers": answers or {},
        "completed": getattr(user, "onboardingCompleted", False) or False,
    }
