from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import yaml

from app.services.skills.types import OpenClawMetadata


class SkillParseError(Exception):
    pass


def parse_skill_md(skill_md_path: Path) -> tuple[dict[str, object], str]:
    raw = skill_md_path.read_text(encoding="utf-8")
    if not raw.startswith("---"):
        raise SkillParseError("Missing YAML frontmatter")

    lines = raw.splitlines(keepends=True)
    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise SkillParseError("Unterminated YAML frontmatter")

    frontmatter_str = "".join(lines[1:end_idx])
    body = "".join(lines[end_idx + 1 :]).lstrip("\n")

    frontmatter = yaml.safe_load(frontmatter_str)
    if not isinstance(frontmatter, dict):
        raise SkillParseError("Frontmatter must be a YAML mapping")

    return cast(dict[str, object], frontmatter), body


def parse_openclaw_metadata(frontmatter: dict[str, object]) -> OpenClawMetadata:
    metadata_obj = frontmatter.get("metadata")
    if metadata_obj is None:
        return {}

    if isinstance(metadata_obj, str):
        try:
            decoded = json.loads(metadata_obj)
        except json.JSONDecodeError as exc:
            raise SkillParseError("metadata must be JSON when provided as string") from exc
        metadata_obj = decoded

    if not isinstance(metadata_obj, dict):
        raise SkillParseError("metadata must be an object")

    openclaw_obj = metadata_obj.get("openclaw")
    if openclaw_obj is None:
        return {}
    if not isinstance(openclaw_obj, dict):
        raise SkillParseError("metadata.openclaw must be an object")

    return cast(OpenClawMetadata, openclaw_obj)

