# Workflow Builder Feedback & Self-Improvement

This document describes the workflow builder feedback system: how it learns from failed runs, logs issues for admin visibility, and what is (and isn't) covered.

## Overview

When a workflow run fails or partially completes, the system can:

1. **Diagnose** — Scan node outputs for issues (failed nodes, null output, unresolved placeholders)
2. **Classify** — Use an LLM to determine if the issue is auto-fixable or requires user action
3. **Fix** — Apply graph patches automatically when possible
4. **Log** — Persist sanitized feedback for admin visibility and future learning

## What Was Built

### Phase 1: Feedback Logging (PII-Safe)

- **`WorkflowRunFeedback` model** — Stores run feedback after failures
- **Sanitizer** (`workflow_feedback_sanitizer.py`) — Removes PII from errors, outputs, and LLM responses before storing:
  - URLs → `[URL]`
  - Emails → `[EMAIL]`
  - Bearer tokens, API keys → redacted
  - Truncates text fields to limit exposure
- **Storage** — Feedback is persisted after each self-improvement run (auto-fixed or user-action-required)

### Phase 2: Admin View

- **Admin tab** — "Workflow Builder Issues" in the Admin portal
- **API endpoint** — `GET /admin/workflow-builder-issues` (admin-only)
- **List UI** — Most recent entries first, with workflow name, classification, auto-fix status, explanation, issues, and fix/required-action text

### Architecture

```
Workflow run (manual, via Workflows page)
    │
    ▼
POST /workflows/{id}/run-stream
    │
    ├── stream_workflow_run() → yields run_done with status
    │
    ▼
If status ∈ {partially_completed, failed}:
    │
    └── Background task: run_self_improvement()
            │
            ├── scan_run_for_issues(node_outputs, graph)
            ├── classify_and_fix() [LLM]
            ├── _persist_feedback() [sanitized]
            └── ai_edit_workflow() if auto-fixable
```

### Key Components

| Component | Location | Purpose |
|-----------|----------|---------|
| `run_self_improvement` | `workflow_self_improve_service.py` | Orchestrates scan → classify → fix → persist |
| `scan_run_for_issues` | Same | Deterministic issue detection (no I/O) |
| `_persist_feedback` | Same | Persists sanitized feedback to DB |
| `workflow_feedback_sanitizer` | `workflow_feedback_sanitizer.py` | PII redaction |
| `WorkflowRunFeedback` | `prisma/schema.prisma` | DB model |
| `admin_list_workflow_builder_issues` | `api/routes/admin.py` | Admin API |
| `WorkflowBuilderIssuesPanel` | `features/admin/components/` | Admin UI |

### Background Execution

Self-improvement runs in a **background task** after the stream yields `run_done`. This ensures:

- Feedback is persisted even if the client disconnects (e.g., user navigates away)
- The client receives `[DONE]` right after `run_done` and can close the stream
- The LLM classification and persistence complete in the background

### Output Format Handling

When a workflow fails due to an exception (e.g., in the gather loop), the run output is stored as:

```json
{"error": "...", "node_outputs": {...}}
```

The route extracts `node_outputs` from this structure before passing to `run_self_improvement`.

---

## What's Not Included

### Cron-Triggered Runs

- **Runs triggered by cron** use `run_workflow()` (non-streaming)
- Self-improvement is only triggered by `stream_workflow_run()` (used by the run-stream endpoint)
- **Cron-triggered failed runs do not trigger self-improvement yet**
- Only manual runs via the Workflows page use the stream and background self-improvement

### Persistent Learning Across Workflows

- Feedback is logged but **not yet injected** into the Workflow Manager or workflow creation session
- The system does not learn from past errors to improve future workflow creation or design
- Future phases could: query `WorkflowRunFeedback` when building workflows, inject "lessons learned" into the Workflow Manager context, or pass feedback into `ai_edit_workflow` for self-improvement edits

### Real-Time Self-Improvement UI

- With background execution, the client no longer sees "Analyzing…", "Applying fix…" in real time during the run
- Feedback appears in the Admin tab after the background task completes

---

## Future Phases

These phases can be added when it makes sense to enable persistent learning from past errors.

### Phase 3: Inject Feedback into Workflow Manager Context

When the main agent delegates to the Workflow Manager, include relevant past feedback as context:

- Query `WorkflowRunFeedback` for the user (last N entries, or by similarity)
- Format as a "Past issues to avoid" block
- Append to the Workflow Manager's `delegation_context` (or equivalent)
- Example: *"Wrong template: use `{{domain}}` not `{{start-1.variables.domain}}`"*

### Phase 4: Inject Feedback into Workflow Creation Session

During the 10-stage session flow (`workflow_session_*`):

- **Stage 6 (Build):** When `workflow_session_build` is called, include a past-feedback block in the tool context so the build step avoids known mistakes
- **Stage 8 (Verify):** If verification fails, optionally store that as feedback for future sessions

### Phase 5: Similarity / Retrieval

To avoid noise, only surface feedback relevant to the current workflow:

- **By workflow:** Only feedback for the same workflow (good for edits)
- **By user:** All feedback for the user (simple, good for new workflows)
- **By semantic similarity:** Embed workflow descriptions or node configs and retrieve similar past failures (more advanced)

Start with "by user" or "by workflow"; add semantic retrieval later if needed.

### Phase 6: Feedback into `ai_edit_workflow`

When self-improvement calls `ai_edit_workflow`, pass past feedback so the editor avoids repeating mistakes:

```python
past_fixes = await get_recent_fixes_for_workflow(user_id, workflow_id, limit=5)
await ai_edit_workflow(
    user_id=...,
    workflow_id=...,
    instruction=fix_instruction,
    context_hints=past_fixes,  # "Similar past fixes: ..."
)
```

### Implementation Order

| Phase | Action |
|-------|--------|
| 3 | Add `get_workflow_feedback_for_user(user_id, limit=10)` helper; pass feedback into Workflow Manager's context when delegating |
| 4 | Pass feedback into `workflow_session_build` (and similar tools) so the build step sees past issues |
| 5 | Optionally pass feedback into `ai_edit_workflow` for self-improvement edits |
| 6 | Add semantic retrieval if feedback should be scoped by workflow similarity |

### Caveats

- **Privacy:** Only use feedback for the same user (or tenant)
- **Staleness:** Prefer recent feedback; cap age or count
- **Token usage:** Keep the "lessons learned" block short (e.g. 3–5 items, ~200 tokens)
- **Quality:** Prefer feedback where `patchApplied=true`; treat `user_action_required` as lower priority or separate

---

## Regenerating Prisma Client

After schema changes, regenerate the Prisma client:

```bash
cd apps/api && prisma generate --schema prisma/schema.prisma
```

---

## Testing

1. Run a workflow that fails (e.g., tool with missing file, invalid config)
2. Wait a few seconds for the background task to finish
3. Open Admin → **Workflow Builder Issues** and refresh
4. Entries should appear with workflow name, classification, auto-fix status, and issues
