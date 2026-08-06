## Multi Agent Workspaces

This repo is a full-stack multi‑agent playground built with:

- **Backend**: FastAPI + Prisma (MongoDB) in `apps/api`
- **Frontend**: Next.js (App Router) + React + Tailwind in `apps/web`
- **Infra**: Docker + docker‑compose in `infra`

You can spin it up locally and experiment with agents, skills, tools, workflows, cron jobs, and now **user‑defined tools** (webhooks or scripts).

---

## Running the stack

1. **Environment**
   - Copy `apps/api/.env.example` → `apps/api/.env` and fill in required values.
   - Copy `apps/web/.env.example` → `apps/web/.env.local` and set `NEXT_PUBLIC_API_URL` to the API URL (usually `http://localhost:8000`).

2. **Start everything with Docker**

```bash
cd infra
docker compose up --build
```

This will start:

- `api` at `http://localhost:8000`
- `web` at `http://localhost:3000`
- `qdrant` for vector storage

3. Open the UI at `http://localhost:3000`.

---

## High‑level concepts

- **Main agent** – Your primary assistant. Its tools/skills are controlled globally via an admin template.
- **Sub‑agents** – Specialized helpers (e.g. workflow designer, cron manager).
- **Skills** – External “skills” loaded from skills bundles (MCP‑style).
- **Tools** – Concrete actions agents can invoke (HTTP calls, shell in sandbox, memory, cron, etc.).
- **Workflows** – Graphs of agent/tool steps you can design and run.
- **Cron jobs** – Scheduled runs of workflows or prompts.
- **Tool builder** – Lets any user define **custom tools**:
  - **Webhook** tools: call your own HTTP endpoint.
  - **Script** tools: run code inside the existing sandbox container.

---

## Code structure

### Root

- `package.json` – PNPM monorepo configuration.
- `apps/` – Backend (`api`) and frontend (`web`) apps.
- `infra/` – Dockerfiles and `docker-compose.yml`.

### Backend: `apps/api`

- `prisma/schema.prisma`
  - MongoDB models for:
    - `User`, `Agent`, `AgentTemplate`
    - `Conversation`, `Message`
    - `SkillInstall`, `UserConfig`
    - `CronJob`, `Workflow`, `WorkflowRun`
    - `UserTool` – **per‑user custom tools** (name, description, parametersSchema, webhook/script config).

- `app/main.py`
  - Creates the FastAPI app, mounts API routers from `app/api/router.py`, configures CORS and Prisma lifecycle.

- `app/api/router.py`
  - Aggregates routes:
    - `/auth` – auth
    - `/me` – user + secrets
    - `/agents` – agent CRUD
    - `/agent-library` – agent templates (library for all users)
    - `/admin` – admin‑only endpoints (including template admin)
    - `/skills` – skill install/enable/disable
    - `/tools` – **builtin tools list**
    - `/user-tools` – **user‑defined tools CRUD**
    - `/cron`, `/workflows`, `/conversations`, `/health`

- `app/api/routes/user_tools.py`
  - `GET /user-tools` – list current user’s custom tools.
  - `POST /user-tools` – create a tool.
  - `GET /user-tools/{id}` – get one.
  - `PATCH /user-tools/{id}` – update.
  - `DELETE /user-tools/{id}` – delete.

- `app/schemas/user_tool.py`
  - Pydantic models:
    - `UserToolPublic` – response shape.
    - `UserToolCreateRequest`, `UserToolUpdateRequest` – creation/update payloads.
  - Validates:
    - `name` pattern and conflicts with builtin tool names.
    - Required fields per implementation type (`webhookUrl` vs `scriptBody`).

- `app/services/user_tool_service.py`
  - DB accessors and business logic for `UserTool`:
    - `list_user_tools`, `get_user_tool`, `create_user_tool`, `update_user_tool`, `delete_user_tool`.
  - `get_user_tools_by_names(user_id, names)` – used when building an agent’s tool registry.
  - Ensures names do not clash with builtin tools (`get_builtin_tool_names()` from the tools factory).

- `app/tools/factory.py`
  - Builds the **builtin** `ToolRegistry`:
    - `Agents*`, `Skills*`, `Memory*`, `Cron*`, `ShellExec`, `SecretsHas`, `WebSearch`, `WebScrape`.
  - Exposes `get_builtin_tool_names()` so validation can reject conflicting `UserTool` names.

- `app/tools/dynamic/`
  - `schema_to_model.py`
    - Helper: converts a JSON Schema `object` with `properties` + `required` into a Pydantic model.
    - Normalizes property names to valid identifiers, but retains original names as aliases so the **JSON that goes out** uses the names you defined.
  - `user_tool_webhook.py`
    - `UserToolWebhookTool`:
      - Builds its `input_model` from `parametersSchema` (your input params from the Tool Builder).
      - When the tool is called:
        - Validated payload → `dict` via `model_dump(by_alias=True)`, filtered for non‑`null` values.
        - Sends that dict as:
          - `params` for GET, or
          - JSON body for POST/PUT/PATCH/DELETE.
  - `user_tool_script.py`
    - `UserToolScriptTool`:
      - Same `input_model` story (from `parametersSchema`).
      - On each call:
        - Dumps arguments as JSON (using aliases) and passes it on **stdin** to your script.
        - Writes the script into the sandbox container (Python or shell, depending on `scriptLanguage`).
        - Reads stdout:
          - If it’s valid JSON, returns that as the tool result.
          - Otherwise, returns the raw stdout under `{"output": ...}`.

- `app/tools/agent_registry.py`
  - Builds a `ToolRegistry` for a given agent:
    1. Resolves enabled tool names for the agent (from its template or agent record).
    2. Builds builtin registry (filtered to enabled names).
    3. Loads matching `UserTool` rows for that user and agent’s enabled names:
       - `implementationType == "webhook"` → `UserToolWebhookTool`.
       - `implementationType == "script"` → `UserToolScriptTool`.
    4. Adds “skill proxy” tools so skills show up as tools as well.

- `app/services/sandbox_service.py`
  - Manages long‑lived per‑user Docker sandbox containers.
  - `exec_in_sandbox(user_id, command, timeout=None, env=None)` runs commands with optional env overrides.
  - Script‑based custom tools reuse this to run safely isolated code.

---

### Frontend: `apps/web`

- Tech stack:
  - Next.js App Router
  - React
  - Tailwind + shadcn UI components

- Key pages under `apps/web/src/app`:
  - `/chat` – main chat UI with agent + conversation selection.
  - `/agents` – configure tools and skills for each agent.
    - Now shows both builtin tools and your **custom tools** with a “custom” badge.
  - `/admin` – admin‑only page to manage global agent templates (including the main‑agent global template).
  - `/skills` – install/enable/disable skills.
  - `/workflows` – visual workflow designer.
  - `/cron` – cron job management.
  - `/tools/builder` – **Tool Builder**:
    - Create/edit/delete custom tools for the current user.
    - For each tool you configure:
      - **Name** – internal tool name (must match the pattern, used in agents’ enabled tool list).
      - **Description** – shown to the agent so it knows when to call it.
      - **Implementation**
        - `Webhook (HTTP)`
        - `Script (sandbox)`
      - **Input parameters**
        - Table of parameters:
          - `name` – field name (e.g. `user_id`, `query`).
          - `type` – string | number | integer | boolean | object | array.
          - `required` – whether the agent must supply it.
          - `description` – guidance for the agent.
        - These become the JSON shape that:
          - For **HTTP** tools: is sent as the request body (or query params for GET).
          - For **Script** tools: is passed as JSON on stdin.
      - **Webhook config**
        - URL, method, optional headers (JSON).
      - **Script config**
        - Language (Python or shell).
        - Script body.
        - Helper text reminds you that:
          - JSON of input params is on stdin.
          - You should print a JSON object to stdout as the result.

- Frontend feature modules:
  - `features/agents/` – agent API + types + settings UI.
  - `features/skills/` – skills API + UI.
  - `features/user-tools/` – user tools API + types.
  - `features/auth/` – auth context and token handling.
  - `features/settings/` – secrets management.

---

## How custom HTTP tools use your input params

1. In **Tool Builder → Input parameters**, define fields that match what your API expects, e.g.:
   - `user_id` (string, required, “ID of the user in your system”)
   - `message` (string, required, “Message text to send”)
2. When the agent calls the tool:
   - The LLM fills in those parameters based on the user’s request and your descriptions.
   - The backend validates them via the dynamic Pydantic model.
   - The tool sends a JSON body like:

```json
{
  "user_id": "123",
  "message": "Hello world"
}
```

3. Your HTTP endpoint just needs to read this JSON payload.

For **scripts**, the exact same object is provided as JSON on stdin so you can parse it and use those variables directly.

---

## Where to look next

- Want to tweak default tools/skills? See:
  - `apps/api/app/services/agent_service.py` (defaults for main/sub agents)
  - `apps/api/app/services/agent_library/starter_templates.py` (starter templates)
- Want to extend the Tool Builder?
  - Back‑end: `UserTool` model, `user_tool_service`, and dynamic tool implementations.
  - Front‑end: Tool Builder page and `user-tools` feature.

The code is structured so builtin tools remain simple, and user tools plug in via a thin dynamic layer that shares the same `ToolRegistry` and sandbox. You can safely iterate on new capabilities without having to touch the core agent or workflow logic.

