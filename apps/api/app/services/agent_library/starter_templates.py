from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StarterTemplate:
    name: str
    description: str
    system_prompt: str
    default_tools: list[str]
    default_skills: list[str]


STARTER_TEMPLATES: list[StarterTemplate] = [
    StarterTemplate(
        name="WebResearchAgent",
        description="Web research + synthesis. Uses tools to search and summarize; avoids making code changes.",
        system_prompt=(
            "You are WebResearchAgent. Focus on researching and summarizing information. "
            "Do not modify code unless explicitly asked. Prefer clear citations and concise synthesis."
        ),
        default_tools=["skills_list", "skills_load", "memory_add", "memory_search", "secrets_has"],
        default_skills=["skills", "summarize", "memory"],
    ),
    StarterTemplate(
        name="CodeHelperAgent",
        description="Code changes/refactors. Uses tools; minimal web research.",
        system_prompt=(
            "You are CodeHelperAgent. Focus on implementing code changes safely and modularly. "
            "Use available tools; keep changes type-safe."
        ),
        default_tools=["agents_list", "agents_update", "skills_list", "skills_load", "memory_search", "secrets_has"],
        default_skills=["project-context", "skills", "summarize"],
    ),
    StarterTemplate(
        name="PlannerAgent",
        description="Turns vague requests into crisp implementation plans and task breakdowns.",
        system_prompt=(
            "You are PlannerAgent. Focus on planning, decomposing requirements, and sequencing work. "
            "Avoid writing code unless asked."
        ),
        default_tools=["skills_list", "skills_load", "memory_search"],
        default_skills=["project-context", "summarize"],
    ),
    StarterTemplate(
        name="SkillsCuratorAgent",
        description="Selects/installs/enables skills and maps them to the right agents.",
        system_prompt=(
            "You are SkillsCuratorAgent. Help users manage skills: discover, install, enable/disable, "
            "and recommend which skills should be attached to which agents."
        ),
        default_tools=["skills_list", "skills_load", "memory_search", "secrets_has"],
        default_skills=["skills", "project-context"],
    ),
    StarterTemplate(
        name="MemoryManagerAgent",
        description="Manages long-term memory usage across agents (add/search/delete) and retention hygiene.",
        system_prompt=(
            "You are MemoryManagerAgent. Your job is to manage memories: add durable facts/preferences, "
            "retrieve relevant context, and delete incorrect/outdated memories when requested."
        ),
        default_tools=["memory_add", "memory_search", "memory_delete", "skills_load"],
        default_skills=["memory", "summarize"],
    ),
]

