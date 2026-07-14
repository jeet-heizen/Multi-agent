"""Pure-local utility tools — no network, no key, instant and always free.

These replace the need for an LLM (agent_call) round-trip whenever a workflow
just needs to reshape, compute, format, or hash data between nodes — making
workflows both faster and cheaper.
"""

from __future__ import annotations

import ast
import base64
import csv as _csv
import hashlib
import io
import json
import operator
import re
import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from pydantic import BaseModel, Field

from app.tools.types import ToolContext


# ---------------------------------------------------------------------------
# datetime_tool
# ---------------------------------------------------------------------------
class DatetimeInput(BaseModel):
    operation: str = Field(
        default="now",
        pattern="^(now|add|diff|format|parse|to_timezone)$",
        description="now | add (offset a time) | diff (between two times) | format | parse | to_timezone.",
    )
    value: str | None = Field(default=None, max_length=100, description="ISO 8601 datetime input (for add/diff/format/parse/to_timezone). Defaults to current UTC time.")
    value2: str | None = Field(default=None, max_length=100, description="Second ISO datetime, for 'diff'.")
    tz: str | None = Field(default=None, max_length=64, description="IANA timezone name, e.g. 'America/New_York' (for now/to_timezone).")
    days: int = Field(default=0, description="Days to add (may be negative) for 'add'.")
    hours: int = Field(default=0, description="Hours to add (may be negative) for 'add'.")
    minutes: int = Field(default=0, description="Minutes to add (may be negative) for 'add'.")
    fmt: str = Field(default="%Y-%m-%d %H:%M:%S %Z", max_length=100, description="strftime format string for 'format'.")


def _parse_dt(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    v = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass(frozen=True)
class DatetimeTool:
    name: str = "datetime_tool"
    description: str = (
        "Work with dates and times locally: current time (optionally in a timezone), add/subtract offsets, "
        "compute the difference between two times, reformat, or convert to another timezone. No network needed."
    )
    input_model: type[BaseModel] = DatetimeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(DatetimeInput, payload)
        try:
            import zoneinfo

            if p.operation == "now":
                dt = datetime.now(zoneinfo.ZoneInfo(p.tz)) if p.tz else datetime.now(timezone.utc)
                return {"iso": dt.isoformat(), "unix": int(dt.timestamp()), "formatted": dt.strftime(p.fmt)}

            if p.operation == "add":
                dt = _parse_dt(p.value) + timedelta(days=p.days, hours=p.hours, minutes=p.minutes)
                return {"iso": dt.isoformat(), "unix": int(dt.timestamp()), "formatted": dt.strftime(p.fmt)}

            if p.operation == "diff":
                a, b = _parse_dt(p.value), _parse_dt(p.value2)
                delta = b - a
                secs = delta.total_seconds()
                return {"seconds": secs, "minutes": secs / 60, "hours": secs / 3600, "days": delta.days, "human": str(delta)}

            if p.operation in ("format", "parse"):
                dt = _parse_dt(p.value)
                return {"iso": dt.isoformat(), "unix": int(dt.timestamp()), "formatted": dt.strftime(p.fmt)}

            if p.operation == "to_timezone":
                dt = _parse_dt(p.value)
                target = zoneinfo.ZoneInfo(p.tz) if p.tz else timezone.utc
                converted = dt.astimezone(target)
                return {"iso": converted.isoformat(), "unix": int(converted.timestamp()), "formatted": converted.strftime(p.fmt)}

            return {"error": f"Unknown operation '{p.operation}'."}
        except Exception as e:
            return {"error": f"datetime operation failed: {e}"}


# ---------------------------------------------------------------------------
# text_transform
# ---------------------------------------------------------------------------
class TextTransformInput(BaseModel):
    text: str = Field(description="Input text to transform.")
    operation: str = Field(
        pattern="^(upper|lower|title|slug|trim|truncate|word_count|char_count|regex_extract|regex_replace|replace)$",
        description="upper|lower|title|slug|trim|truncate|word_count|char_count|regex_extract|regex_replace|replace.",
    )
    pattern: str | None = Field(default=None, max_length=1000, description="Regex pattern (for regex_extract/regex_replace) or literal find (for replace).")
    replacement: str = Field(default="", max_length=2000, description="Replacement text (for regex_replace/replace).")
    limit: int = Field(default=200, ge=1, le=100000, description="Character limit for 'truncate'.")


@dataclass(frozen=True)
class TextTransformTool:
    name: str = "text_transform"
    description: str = (
        "Transform text locally: change case, slugify, trim, truncate, count words/chars, or run a regex "
        "extract/replace. Use this instead of an AI step for simple deterministic string work."
    )
    input_model: type[BaseModel] = TextTransformInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(TextTransformInput, payload)
        t = p.text
        try:
            if p.operation == "upper":
                return {"result": t.upper()}
            if p.operation == "lower":
                return {"result": t.lower()}
            if p.operation == "title":
                return {"result": t.title()}
            if p.operation == "trim":
                return {"result": t.strip()}
            if p.operation == "slug":
                s = re.sub(r"[^\w\s-]", "", t.lower()).strip()
                return {"result": re.sub(r"[\s_-]+", "-", s)}
            if p.operation == "truncate":
                return {"result": t[: p.limit] + ("…" if len(t) > p.limit else "")}
            if p.operation == "word_count":
                return {"result": len(t.split())}
            if p.operation == "char_count":
                return {"result": len(t)}
            if p.operation == "regex_extract":
                if not p.pattern:
                    return {"error": "pattern is required for regex_extract."}
                return {"result": re.findall(p.pattern, t)}
            if p.operation == "regex_replace":
                if not p.pattern:
                    return {"error": "pattern is required for regex_replace."}
                return {"result": re.sub(p.pattern, p.replacement, t)}
            if p.operation == "replace":
                if p.pattern is None:
                    return {"error": "pattern (the text to find) is required for replace."}
                return {"result": t.replace(p.pattern, p.replacement)}
            return {"error": f"Unknown operation '{p.operation}'."}
        except re.error as e:
            return {"error": f"Invalid regex: {e}"}


# ---------------------------------------------------------------------------
# csv_tool
# ---------------------------------------------------------------------------
class CsvToolInput(BaseModel):
    operation: str = Field(pattern="^(parse|build)$", description="parse = CSV text → list of row objects; build = list of row objects → CSV text.")
    data: str = Field(description="CSV text (for parse) or a JSON array of objects (for build).")
    delimiter: str = Field(default=",", min_length=1, max_length=1, description="Field delimiter (default ',').")


@dataclass(frozen=True)
class CsvTool:
    name: str = "csv_tool"
    description: str = (
        "Convert between CSV and JSON locally. 'parse' turns CSV text into a list of row objects (first row = headers); "
        "'build' turns a JSON array of objects into CSV text. No network needed."
    )
    input_model: type[BaseModel] = CsvToolInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(CsvToolInput, payload)
        try:
            if p.operation == "parse":
                reader = _csv.DictReader(io.StringIO(p.data), delimiter=p.delimiter)
                rows = [dict(r) for r in reader]
                return {"row_count": len(rows), "rows": rows}
            # build
            parsed = json.loads(p.data)
            if not isinstance(parsed, list) or not parsed:
                return {"error": "For 'build', data must be a non-empty JSON array of objects."}
            fieldnames: list[str] = []
            for row in parsed:
                for k in (row or {}).keys():
                    if k not in fieldnames:
                        fieldnames.append(k)
            buf = io.StringIO()
            writer = _csv.DictWriter(buf, fieldnames=fieldnames, delimiter=p.delimiter)
            writer.writeheader()
            for row in parsed:
                writer.writerow(row)
            return {"csv": buf.getvalue(), "row_count": len(parsed)}
        except (json.JSONDecodeError, _csv.Error, ValueError) as e:
            return {"error": f"CSV operation failed: {e}"}


# ---------------------------------------------------------------------------
# hash_encode
# ---------------------------------------------------------------------------
class HashEncodeInput(BaseModel):
    text: str = Field(description="Input text.")
    operation: str = Field(
        pattern="^(md5|sha1|sha256|base64_encode|base64_decode|url_encode|url_decode|uuid)$",
        description="md5|sha1|sha256|base64_encode|base64_decode|url_encode|url_decode|uuid.",
    )


@dataclass(frozen=True)
class HashEncodeTool:
    name: str = "hash_encode"
    description: str = (
        "Hash or encode text locally: md5 / sha1 / sha256 digests, base64 encode/decode, URL encode/decode, "
        "or generate a random UUID (text is ignored for uuid). No network needed."
    )
    input_model: type[BaseModel] = HashEncodeInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        from urllib.parse import quote, unquote

        p = cast(HashEncodeInput, payload)
        try:
            data = p.text.encode("utf-8")
            if p.operation in ("md5", "sha1", "sha256"):
                return {"result": hashlib.new(p.operation, data).hexdigest()}
            if p.operation == "base64_encode":
                return {"result": base64.b64encode(data).decode("ascii")}
            if p.operation == "base64_decode":
                return {"result": base64.b64decode(p.text).decode("utf-8", errors="replace")}
            if p.operation == "url_encode":
                return {"result": quote(p.text, safe="")}
            if p.operation == "url_decode":
                return {"result": unquote(p.text)}
            if p.operation == "uuid":
                return {"result": str(uuid.uuid4())}
            return {"error": f"Unknown operation '{p.operation}'."}
        except Exception as e:
            return {"error": f"Encode/hash failed: {e}"}


# ---------------------------------------------------------------------------
# math_eval
# ---------------------------------------------------------------------------
_ALLOWED_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        return _ALLOWED_BINOPS[type(node.op)](_safe_eval(node.left), _safe_eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Unsupported expression element")


class MathEvalInput(BaseModel):
    expression: str | None = Field(default=None, max_length=500, description="Arithmetic expression using + - * / // %% ** and parentheses, e.g. '(12000*0.08)/12'.")
    numbers: list[float] | None = Field(default=None, description="A list of numbers, for statistical operations.")
    operation: str | None = Field(default=None, pattern="^(sum|mean|median|min|max|stdev)$", description="Stat over 'numbers': sum|mean|median|min|max|stdev.")


@dataclass(frozen=True)
class MathEvalTool:
    name: str = "math_eval"
    description: str = (
        "Do math locally and safely (no code execution): evaluate an arithmetic 'expression', or compute a "
        "statistic (sum/mean/median/min/max/stdev) over a list of 'numbers'. No network needed."
    )
    input_model: type[BaseModel] = MathEvalInput

    async def run(self, ctx: ToolContext, payload: BaseModel) -> dict[str, object]:
        p = cast(MathEvalInput, payload)
        if p.numbers is not None and p.operation:
            nums = p.numbers
            if not nums:
                return {"error": "numbers list is empty."}
            fns = {"sum": sum, "mean": statistics.mean, "median": statistics.median, "min": min, "max": max,
                   "stdev": (lambda x: statistics.stdev(x) if len(x) > 1 else 0.0)}
            return {"result": fns[p.operation](nums)}
        if p.expression:
            try:
                tree = ast.parse(p.expression, mode="eval")
                return {"result": _safe_eval(tree)}
            except (SyntaxError, ValueError, ZeroDivisionError) as e:
                return {"error": f"Could not evaluate expression: {e}"}
        return {"error": "Provide either 'expression', or 'numbers' + 'operation'."}
