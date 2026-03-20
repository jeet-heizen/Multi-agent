"""Self-improving workflow service.

After a workflow run completes with failures, this service:
1. Deterministically scans node outputs for issues (no I/O)
2. Classifies each issue as auto-fixable or user-action-required via LLM
3. Applies a graph patch via ai_edit_workflow() if auto-fixable
4. Yields SSE events throughout so the frontend can show live status
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, AsyncIterator

logger = logging.getLogger(__name__)

_PLACEHOLDER_RE = re.compile(r"\{\{[^}]+\}\}")


# ---------------------------------------------------------------------------
# Deterministic issue scanner — pure function, no I/O
# ---------------------------------------------------------------------------

def _str_snippet(value: Any, max_len: int = 200) -> str | None:
    """Return a short string representation of a value, or None."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text[:max_len] if len(text) > max_len else text


def _has_unresolved_placeholders(value: Any) -> bool:
    """Recursively check if any string in the value still contains {{...}}."""
    if isinstance(value, str):
        return bool(_PLACEHOLDER_RE.search(value))
    if isinstance(value, dict):
        return any(_has_unresolved_placeholders(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_unresolved_placeholders(v) for v in value)
    return False


def scan_run_for_issues(
    node_outputs: dict[str, Any],
    graph: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return a list of issue dicts found in node_outputs.

    Checks:
    - Nodes with status == "failed"
    - agent_call nodes with None or empty string output
    - Any output still containing unresolved {{...}} placeholders

    Returns [] if everything looks clean.
    """
    # Build a quick lookup of node metadata from the graph
    node_meta: dict[str, dict[str, Any]] = {}
    for node in graph.get("nodes", []):
        nid = node.get("id", "")
        node_meta[nid] = {
            "type": node.get("type", "unknown"),
            "label": (node.get("data") or {}).get("label", nid),
        }

    issues: list[dict[str, Any]] = []

    for node_id, output in node_outputs.items():
        # Skip the injected "user" metadata key
        if node_id == "user" or not isinstance(output, dict):
            continue

        node_type = node_meta.get(node_id, {}).get("type", "unknown")
        node_label = node_meta.get(node_id, {}).get("label", node_id)
        status = output.get("status")
        error = output.get("error")
        error_type = output.get("error_type")
        raw_output = output.get("output")

        # 1. Explicitly failed nodes
        if status == "failed":
            issues.append(
                {
                    "node_id": node_id,
                    "node_type": node_type,
                    "node_label": node_label,
                    "issue_type": "node_failed",
                    "error": error,
                    "error_type": error_type,
                    "output_snippet": _str_snippet(raw_output),
                }
            )
            continue

        # 2. Agent call nodes that produced no meaningful output
        if node_type == "agent_call" and status == "completed":
            if raw_output is None or (isinstance(raw_output, str) and not raw_output.strip()):
                issues.append(
                    {
                        "node_id": node_id,
                        "node_type": node_type,
                        "node_label": node_label,
                        "issue_type": "null_output",
                        "error": None,
                        "error_type": None,
                        "output_snippet": None,
                    }
                )
                continue

        # 3. Unresolved placeholders in output (template rendering failed partially)
        if status == "completed" and _has_unresolved_placeholders(raw_output):
            issues.append(
                {
                    "node_id": node_id,
                    "node_type": node_type,
                    "node_label": node_label,
                    "issue_type": "unresolved_placeholder",
                    "error": None,
                    "error_type": None,
                    "output_snippet": _str_snippet(raw_output),
                }
            )

    return issues


# ---------------------------------------------------------------------------
# LLM classifier
# ---------------------------------------------------------------------------

def _build_tools_catalog() -> str:
    """Build the same tool catalog string used by ai_edit_workflow."""
    from app.tools.factory import build_tool_registry

    registry = build_tool_registry()
    tool_lines: list[str] = []
    for t in registry.list_tools():
        schema = t.input_model.model_json_schema()
        props = schema.get("properties", {})
        required = set(schema.get("required", []))
        param_parts: list[str] = []
        for pname, pdef in props.items():
            ptype = pdef.get("type", "any")
            req_marker = " (required)" if pname in required else " (optional)"
            pdesc = pdef.get("description", "")
            param_parts.append(f"    - {pname}: {ptype}{req_marker} — {pdesc}")
        params_str = "\n".join(param_parts) if param_parts else "    (no parameters)"
        tool_lines.append(
            f'  toolName: "{t.name}"\n  description: {t.description}\n  args schema:\n{params_str}'
        )
    return "\n\n".join(tool_lines)


def _build_system_prompt(tools_catalog: str, agents_info: str) -> str:
    return f"""You are a workflow diagnostics and repair agent. A workflow has just finished running and one or more nodes failed or produced bad output. Your job is to deeply understand WHY it broke and produce a precise fix.

## Step-by-step reasoning process
Before writing your JSON answer, work through these steps mentally:
1. Read the full workflow structure — understand what each node is supposed to do, what inputs it expects, and what outputs downstream nodes depend on.
2. Trace the execution path — follow the edges from start to the failed node. What did each preceding node produce? Were those outputs in the format the failed node expected?
3. Identify the root cause — is the error in the node config itself (wrong toolName, bad args, wrong template ref, missing variable) or is it caused by something the user must provide (missing secret, bad URL, missing OAuth, non-existent agent)?
4. If auto-fixable, write a precise graph-edit instruction that names the exact node label, the exact field to change, and the exact correct value. Reference real toolNames and arg keys from the catalog below.

## Available tools — use EXACT toolName values and correct arg key names
{tools_catalog}

## Available agents for this user
{agents_info}

## Template variable system — read carefully
- `{{{{variableName}}}}` resolves a start-node variable by name (e.g. `{{{{domain}}}}`)
- `{{{{nodeId.output}}}}` resolves a previous node's output (e.g. `{{{{agent-1.output}}}}`)
- `{{{{nodeId.someField}}}}` resolves a nested field on a node's output object
- NEVER use `{{{{start-1.variables.domain}}}}` — the start node does NOT appear in node_outputs, so this will always be an unresolved placeholder
- Every `{{{{variableName}}}}` reference MUST have a matching entry in the start node's `variables` dict with a non-empty default value

## What is AUTO-FIXABLE (you edit the graph to fix it)
- Wrong template variable syntax — e.g. `{{{{start-1.variables.x}}}}` should be `{{{{x}}}}`
- `{{{{nodeId.field}}}}` references a field that doesn't exist on that node's output — fix the field name
- A start-node variable is used but not declared in the start node's `variables` dict
- Tool node has a wrong, misspelled, or non-existent toolName — correct it to the exact name from the catalog
- Tool node args use wrong key names or wrong value types — fix using the exact schema from the catalog
- Tool node is missing a required arg — add it with a sensible value inferred from context
- Agent node prompt is empty or missing — write a clear task description based on the workflow intent
- Agent node has an empty or null agentId but a valid agent exists in the list above that matches the intent
- Condition expression is syntactically broken — fix the expression

## What requires USER ACTION (you cannot fix it)
- A `{{{{SECRET_NAME}}}}` placeholder that is not in the user's secrets store — user must add the secret
- An HTTP URL that is invalid, unreachable, or returns auth errors — user must provide a working URL
- Missing OAuth token (Google, Twitter, Slack, etc.) — user must connect the integration
- agentId references an agent that does NOT exist in the "Available agents" list — user must create that agent
- External API rate limit or quota exceeded — user must wait or upgrade their plan
- Permission denied by an external service — user must grant the required permission

## Fix instruction format
`fix_instruction` must be a single clear natural-language instruction to the AI graph editor. Be explicit:
- Name the exact node by its label (e.g. "In the 'Fetch Data' tool_call node, ...")
- State what field to change and what to change it to
- If multiple nodes need changes, describe each change in sequence in one instruction

## Output format — return ONLY this JSON, no markdown, no extra text
{{
  "classification": "auto_fixable" | "user_action_required",
  "explanation": "One clear sentence: what broke and why.",
  "fix_instruction": "Full graph-edit instruction covering all necessary changes. Omit if user_action_required.",
  "required_action": "Step-by-step instructions for the user. Omit if auto_fixable."
}}"""


def _build_execution_trace(
    graph: dict[str, Any],
    node_outputs: dict[str, Any],
    issues: list[dict[str, Any]],
) -> str:
    """Build a rich, annotated execution trace for the LLM to reason over.

    Instead of raw JSON dumps, this produces a structured narrative that shows:
    - The full config of every node (what it was supposed to do)
    - The actual output / error for every node that ran
    - Clear annotation of which nodes failed and why
    - The edge connections so the LLM understands data flow
    """
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])

    # Build lookup maps
    node_by_id: dict[str, dict[str, Any]] = {n["id"]: n for n in nodes}
    # outgoing edges: source_id -> list of targets
    outgoing: dict[str, list[str]] = {}
    for e in edges:
        outgoing.setdefault(e["source"], []).append(e["target"])

    # Issue index for quick lookup
    failed_node_ids = {iss["node_id"] for iss in issues}

    lines: list[str] = []

    # ── Section 1: Workflow node configs ──────────────────────────────────────
    lines.append("=" * 60)
    lines.append("WORKFLOW STRUCTURE (full node configurations)")
    lines.append("=" * 60)
    for node in nodes:
        nid = node.get("id", "?")
        ntype = node.get("type", "?")
        data = node.get("data") or {}
        label = data.get("label", nid)
        marker = " ← FAILED" if nid in failed_node_ids else ""
        lines.append(f"\nNode: [{ntype.upper()}] \"{label}\" (id: {nid}){marker}")
        lines.append(f"  Connects to: {outgoing.get(nid, []) or '(end of flow)'}")

        if ntype == "agent_call":
            lines.append(f"  agentId : {data.get('agentId') or '(not set)'}")
            lines.append(f"  prompt  : {data.get('prompt') or '(empty)'}")
        elif ntype == "tool_call":
            lines.append(f"  toolName: {data.get('toolName') or '(not set)'}")
            args = data.get("args") or {}
            if args:
                lines.append(f"  args    :")
                for k, v in args.items():
                    lines.append(f"    {k}: {json.dumps(v)}")
            else:
                lines.append(f"  args    : (none)")
        elif ntype == "condition":
            lines.append(f"  condition: {data.get('condition') or '(empty)'}")
        elif ntype == "api_call":
            lines.append(f"  method  : {data.get('method') or 'GET'}")
            lines.append(f"  url     : {data.get('url') or '(not set)'}")
            headers = data.get("apiHeaders") or []
            if headers:
                lines.append(f"  headers : {json.dumps(headers)}")
            lines.append(f"  body    : [{data.get('bodyType', 'none')}] {data.get('bodyContent') or ''}")
        elif ntype == "start":
            variables = data.get("variables") or {}
            if variables:
                lines.append(f"  variables (start inputs):")
                for k, v in variables.items():
                    lines.append(f"    {k} = {json.dumps(v)}")
            else:
                lines.append(f"  variables: (none defined)")

    # ── Section 2: Edge / data flow map ───────────────────────────────────────
    lines.append("\n" + "=" * 60)
    lines.append("DATA FLOW (edges)")
    lines.append("=" * 60)
    if edges:
        for e in edges:
            src = node_by_id.get(e["source"], {})
            tgt = node_by_id.get(e["target"], {})
            src_label = (src.get("data") or {}).get("label", e["source"])
            tgt_label = (tgt.get("data") or {}).get("label", e["target"])
            handle = f" [{e.get('sourceHandle')}]" if e.get("sourceHandle") else ""
            lines.append(f'  "{src_label}"{handle}  →  "{tgt_label}"')
    else:
        lines.append("  (no edges)")

    # ── Section 3: Execution results per node ─────────────────────────────────
    lines.append("\n" + "=" * 60)
    lines.append("EXECUTION RESULTS (what actually happened at runtime)")
    lines.append("=" * 60)
    relevant = {
        nid: out
        for nid, out in node_outputs.items()
        if nid != "user" and isinstance(out, dict)
    }
    for nid, out in relevant.items():
        node = node_by_id.get(nid, {})
        label = (node.get("data") or {}).get("label", nid)
        status = out.get("status", "?")
        marker = " ← FAILED" if status == "failed" else (" ← ISSUE" if nid in failed_node_ids else "")
        lines.append(f"\nNode \"{label}\" (id: {nid})  status={status}{marker}")
        if out.get("error"):
            lines.append(f"  ERROR     : {out['error']}")
        if out.get("error_type"):
            lines.append(f"  error_type: {out['error_type']}")
        raw_out = out.get("output")
        if raw_out is not None:
            raw_str = raw_out if isinstance(raw_out, str) else json.dumps(raw_out, default=str)
            # Show full output for failed/issue nodes, truncate for clean ones
            if nid in failed_node_ids or status == "failed":
                lines.append(f"  output    : {raw_str}")
            else:
                lines.append(f"  output    : {raw_str[:500]}{'...' if len(raw_str) > 500 else ''}")
        if out.get("condition") is not None:
            lines.append(f"  condition : {out['condition']} → {out.get('result')}")

    # ── Section 4: Detected issues summary ────────────────────────────────────
    lines.append("\n" + "=" * 60)
    lines.append("DETECTED ISSUES (what the scanner found)")
    lines.append("=" * 60)
    for iss in issues:
        lines.append(f"\n  Node \"{iss['node_label']}\" (id: {iss['node_id']}, type: {iss['node_type']})")
        lines.append(f"  Issue type : {iss['issue_type']}")
        if iss.get("error"):
            lines.append(f"  Error      : {iss['error']}")
        if iss.get("error_type"):
            lines.append(f"  Error type : {iss['error_type']}")
        if iss.get("output_snippet"):
            lines.append(f"  Output     : {iss['output_snippet']}")

    return "\n".join(lines)


async def classify_and_fix(
    *,
    user_id: str,
    workflow_id: str,
    graph: dict[str, Any],
    node_outputs: dict[str, Any],
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    """Call the LLM to classify issues and generate a fix instruction or user guidance."""
    from app.db.client import prisma
    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage
    from langchain_core.messages import HumanMessage, SystemMessage

    # Build tool catalog and agent list for rich context
    tools_catalog = _build_tools_catalog()
    agents = await prisma.agent.find_many(where={"userId": user_id})
    agents_info = (
        "\n".join(f'  - id: "{a.id}", name: "{a.name}", kind: "{a.kind}"' for a in agents)
        if agents
        else "  (none configured)"
    )

    system_prompt = _build_system_prompt(tools_catalog, agents_info)

    # Build the rich annotated execution trace instead of raw JSON dumps
    execution_trace = _build_execution_trace(graph, node_outputs, issues)

    user_msg = (
        "A workflow has just failed. Analyse the full execution trace below, "
        "identify the root cause, and return your diagnosis as JSON.\n\n"
        + execution_trace
    )

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    response = await model.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
    )

    try:
        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="workflow_self_improve",
            )
    except Exception:
        logger.exception("Failed to log token usage for workflow self-improvement")

    raw = response.content if hasattr(response, "content") else str(response)
    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence):]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        # Best-effort fallback: treat as unknown, ask user to check
        logger.warning("Self-improve classifier returned invalid JSON: %s", raw[:200])
        return {
            "classification": "user_action_required",
            "explanation": "Could not automatically diagnose the issue.",
            "required_action": (
                "Please review the failed nodes in the workflow run output and check "
                "that all required secrets, agent configurations, and tool arguments are correct."
            ),
        }

    # Normalize: ensure required fields are present
    if "classification" not in result:
        result["classification"] = "user_action_required"
    if "explanation" not in result:
        result["explanation"] = "An unknown error occurred during workflow execution."

    return result


# ---------------------------------------------------------------------------
# Persist feedback (PII-sanitized) for admin view and future learning
# ---------------------------------------------------------------------------

def _persist_feedback(
    *,
    user_id: str,
    workflow_id: str,
    run_id: str,
    run_status: str,
    classification: str,
    patch_applied: bool,
    issues: list[dict[str, Any]],
    result: dict[str, Any],
) -> None:
    """Persist workflow run feedback. Best-effort; logs and swallows errors."""
    try:
        from app.db.client import prisma
        from app.services.workflow_feedback_sanitizer import sanitize_issues, sanitize_text

        await prisma.workflowrunfeedback.create(
            data={
                "userId": user_id,
                "workflowId": workflow_id,
                "runId": run_id,
                "runStatus": run_status,
                "classification": classification,
                "patchApplied": patch_applied,
                "issues": sanitize_issues(issues),
                "explanation": sanitize_text(result.get("explanation")),
                "fixInstruction": sanitize_text(result.get("fix_instruction")),
                "requiredAction": sanitize_text(result.get("required_action")),
            }
        )
    except Exception:
        logger.exception("Failed to persist workflow run feedback")


# ---------------------------------------------------------------------------
# Main orchestrator — async generator that yields SSE event dicts
# ---------------------------------------------------------------------------

async def run_self_improvement(
    *,
    user_id: str,
    workflow_id: str,
    run_id: str,
    run_status: str,
    node_outputs: dict[str, Any],
    graph: dict[str, Any],
) -> AsyncIterator[dict[str, Any]]:
    """Async generator that yields self_improve_* SSE event dicts.

    Yields nothing if no issues are detected.
    """
    try:
        # Step 1: deterministic scan — no I/O
        issues = scan_run_for_issues(node_outputs, graph)
        if not issues:
            # Clean run — nothing to do
            return

        # Step 2: announce we're running
        yield {"type": "self_improve_start"}

        # Step 3: classify via LLM
        yield {"type": "self_improve_classifying"}
        result = await classify_and_fix(
            user_id=user_id,
            workflow_id=workflow_id,
            graph=graph,
            node_outputs=node_outputs,
            issues=issues,
        )

        classification = result.get("classification", "user_action_required")
        explanation = result.get("explanation", "")

        if classification == "auto_fixable":
            fix_instruction = result.get("fix_instruction", "")
            if not fix_instruction:
                # Fallback: treat as user action if no instruction was generated
                _persist_feedback(
                    user_id=user_id,
                    workflow_id=workflow_id,
                    run_id=run_id,
                    run_status=run_status,
                    classification=classification,
                    patch_applied=False,
                    issues=issues,
                    result=result,
                )
                yield {
                    "type": "self_improve_done",
                    "outcome": "user_action_required",
                    "explanation": explanation,
                    "required_action": (
                        "The system detected an issue but could not generate an automatic fix. "
                        "Please review the workflow configuration manually."
                    ),
                }
                return

            # Step 4: apply the fix
            yield {"type": "self_improve_fixing"}

            from app.services.workflow_service import ai_edit_workflow
            await ai_edit_workflow(
                user_id=user_id,
                workflow_id=workflow_id,
                instruction=fix_instruction,
            )

            _persist_feedback(
                user_id=user_id,
                workflow_id=workflow_id,
                run_id=run_id,
                run_status=run_status,
                classification=classification,
                patch_applied=True,
                issues=issues,
                result=result,
            )
            yield {
                "type": "self_improve_done",
                "outcome": "fixed",
                "explanation": explanation,
                "patch_applied": True,
            }

        else:
            # user_action_required
            _persist_feedback(
                user_id=user_id,
                workflow_id=workflow_id,
                run_id=run_id,
                run_status=run_status,
                classification=classification,
                patch_applied=False,
                issues=issues,
                result=result,
            )
            required_action = result.get(
                "required_action",
                "Please review the workflow configuration and ensure all required credentials and inputs are provided.",
            )
            yield {
                "type": "self_improve_done",
                "outcome": "user_action_required",
                "explanation": explanation,
                "required_action": required_action,
            }

    except Exception as exc:
        logger.exception("Self-improvement failed for workflow %s run %s", workflow_id, run_id)
        yield {"type": "self_improve_error", "message": str(exc)}
