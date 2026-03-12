import unittest
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, patch

# Make `apps/api` importable so `import app...` works when
# running `python -m unittest apps/api/app/tests/test_usage_events.py -v`.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class TestLibraryMetricsSchemaImport(unittest.TestCase):
    def test_library_add_metrics_response_imports(self) -> None:
        from app.schemas.library_metrics import LibraryAddMetricsResponse

        self.assertIsNotNone(LibraryAddMetricsResponse)


class TestUsageEventPrismaSchema(unittest.TestCase):
    def test_schema_contains_usage_event_model(self):
        this_file = Path(__file__).resolve()
        schema_path = None
        for parent in (this_file.parent,) + tuple(this_file.parents):
            candidate = parent / "apps" / "api" / "prisma" / "schema.prisma"
            if candidate.is_file():
                schema_path = candidate
                break
        if schema_path is None:
            self.fail("Could not locate apps/api/prisma/schema.prisma")

        schema_text = schema_path.read_text(encoding="utf-8")

        match = re.search(
            r"model\s+UsageEvent\s*\{.*?^\}",
            schema_text,
            flags=re.DOTALL | re.MULTILINE,
        )
        if match is None:
            self.fail("Could not find model UsageEvent block")
        usage_event_block = match.group(0)

        for field_name in ("userId", "kind", "status", "createdAt"):
            self.assertRegex(
                usage_event_block,
                rf"(?m)^\s*{re.escape(field_name)}\s+",
                f"UsageEvent block missing field '{field_name}'",
            )

        self.assertIn("@@index([userId, kind, createdAt])", usage_event_block)


class TestUsageEventService(unittest.IsolatedAsyncioTestCase):
    async def test_log_usage_event_awaits_prisma_create(self):
        try:
            from app.services.usage_event_service import log_usage_event
        except ModuleNotFoundError as exc:
            self.fail(f"Expected usage_event_service module to exist: {exc}")

        create_mock = AsyncMock()
        fake_prisma = SimpleNamespace(usageevent=SimpleNamespace(create=create_mock))

        from app.services import usage_event_service

        usage_event_service.prisma = fake_prisma

        await log_usage_event(
            user_id="u1",
            conversation_id="c1",
            agent_id="a1",
            kind="invocation",
            target_type="tool",
            name="search",
            target_id="t1",
            status="ok",
            meta={"k": "v"},
        )

        create_mock.assert_awaited_once()
        create_mock.assert_awaited_once_with(
            data={
                "userId": "u1",
                "conversationId": "c1",
                "agentId": "a1",
                "kind": "invocation",
                "targetType": "tool",
                "name": "search",
                "targetId": "t1",
                "status": "ok",
                "meta": {"k": "v"},
                "createdAt": ANY,
            }
        )


class TestUsageRankingsPlumbing(unittest.TestCase):
    def test_usage_rankings_schema_and_service_imports(self) -> None:
        from app.schemas.usage_rankings import UsageRankingsResponse
        from app.services.usage_rankings_service import get_user_rankings

        self.assertIsNotNone(UsageRankingsResponse)
        self.assertTrue(callable(get_user_rankings))


class TestUsageRankingsRoute(unittest.IsolatedAsyncioTestCase):
    async def test_route_calls_get_user_rankings_with_current_user_id(self) -> None:
        # app.api.routes.usage imports prisma + pydantic_settings at module import time.
        # Stub them so this unit test can run without those dependencies installed.
        if "fastapi" not in sys.modules:
            import types

            fastapi_mod = types.ModuleType("fastapi")

            class APIRouter:  # pragma: no cover
                def get(self, *args, **kwargs):
                    def deco(fn):
                        return fn

                    return deco

            def Depends(dep=None):  # pragma: no cover
                return dep

            class HTTPException(Exception):  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    super().__init__("HTTPException")

            fastapi_mod.APIRouter = APIRouter
            fastapi_mod.Depends = Depends
            fastapi_mod.HTTPException = HTTPException
            fastapi_mod.status = SimpleNamespace(
                HTTP_401_UNAUTHORIZED=401,
                HTTP_403_FORBIDDEN=403,
            )
            sys.modules["fastapi"] = fastapi_mod

            security_mod = types.ModuleType("fastapi.security")

            class HTTPAuthorizationCredentials:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    self.scheme = "bearer"
                    self.credentials = ""

            class HTTPBearer:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            security_mod.HTTPAuthorizationCredentials = HTTPAuthorizationCredentials
            security_mod.HTTPBearer = HTTPBearer
            sys.modules["fastapi.security"] = security_mod

        if "pydantic_settings" not in sys.modules:
            import types

            pydantic_settings = types.ModuleType("pydantic_settings")

            class BaseSettings:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            pydantic_settings.BaseSettings = BaseSettings
            pydantic_settings.SettingsConfigDict = dict
            sys.modules["pydantic_settings"] = pydantic_settings

        if "prisma" not in sys.modules or not hasattr(sys.modules.get("prisma"), "Prisma"):
            import types

            prisma_mod = types.ModuleType("prisma")
            prisma_mod.__path__ = []  # treat as package for prisma.models imports
            prisma_models = types.ModuleType("prisma.models")

            class Prisma:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            prisma_mod.Prisma = Prisma
            prisma_models.User = type("User", (), {})
            sys.modules["prisma"] = prisma_mod
            sys.modules["prisma.models"] = prisma_models

        # Other tests may have already stubbed prisma.models without User.
        if "prisma.models" in sys.modules and not hasattr(sys.modules["prisma.models"], "User"):
            sys.modules["prisma.models"].User = type("User", (), {})

        if "jose" not in sys.modules:
            import types

            jose_mod = types.ModuleType("jose")
            jwt_mod = types.ModuleType("jose.jwt")

            class JWTError(Exception):  # pragma: no cover
                pass

            def encode(*args, **kwargs):  # pragma: no cover
                return "token"

            def decode(*args, **kwargs):  # pragma: no cover
                raise JWTError("decode should not be called in this test")

            jwt_mod.encode = encode
            jwt_mod.decode = decode
            jose_mod.JWTError = JWTError
            jose_mod.jwt = jwt_mod
            sys.modules["jose"] = jose_mod
            sys.modules["jose.jwt"] = jwt_mod

        if "passlib" not in sys.modules:
            import types

            passlib_mod = types.ModuleType("passlib")
            context_mod = types.ModuleType("passlib.context")

            class CryptContext:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

                def hash(self, *args, **kwargs):
                    raise RuntimeError("hash should not be called in this test")

                def verify(self, *args, **kwargs):
                    raise RuntimeError("verify should not be called in this test")

            context_mod.CryptContext = CryptContext
            passlib_mod.context = context_mod
            sys.modules["passlib"] = passlib_mod
            sys.modules["passlib.context"] = context_mod

        from app.api.routes import usage as usage_routes
        from app.schemas.usage_rankings import UsageRankingsResponse

        current_user = SimpleNamespace(id="u1")
        expected = UsageRankingsResponse(
            days=30,
            tools=[],
            skills=[],
            workflows=[],
            cronJobs=[],
            subagents=[],
        )

        with patch("app.api.routes.usage.get_user_rankings", new_callable=AsyncMock) as mock:
            mock.return_value = expected
            result = await usage_routes.get_usage_rankings(days=30, current_user=current_user)

        mock.assert_awaited_once_with(user_id="u1", days=30)
        self.assertEqual(result, expected)


class TestToolRegistryUsageEvents(unittest.IsolatedAsyncioTestCase):
    async def test_tool_registry_invoke_logs_tool_invocation(self):
        from pydantic import BaseModel

        from app.tools.registry import ToolRegistry
        from app.tools.types import ToolContext

        class NoopInput(BaseModel):
            pass

        class NoopTool:
            name = "noop"
            description = "noop"
            input_model = NoopInput

            async def run(self, ctx, payload):
                return {"ok": True}

        registry = ToolRegistry([NoopTool()])
        ctx = ToolContext(user_id="u1", agent_id="a1", conversation_id="c1")

        with patch(
            "app.tools.registry.log_usage_event_best_effort", new_callable=AsyncMock
        ) as log_mock:
            result = await registry.invoke(name="noop", ctx=ctx, arguments_json="{}")

        self.assertEqual(result, {"ok": True})
        self.assertGreaterEqual(log_mock.await_count, 1)

    async def test_tool_registry_invoke_logs_skill_invocation_twice(self):
        from pydantic import BaseModel

        from app.tools.registry import ToolRegistry
        from app.tools.types import ToolContext

        class NoopInput(BaseModel):
            pass

        class SkillTool:
            name = "skill_example"
            description = "skill"
            input_model = NoopInput

            async def run(self, ctx, payload):
                return {"ok": True}

        registry = ToolRegistry([SkillTool()])
        ctx = ToolContext(user_id="u1", agent_id="a1", conversation_id="c1")

        with patch(
            "app.tools.registry.log_usage_event_best_effort", new_callable=AsyncMock
        ) as log_mock:
            await registry.invoke(name="skill_example", ctx=ctx, arguments_json="{}")

        self.assertEqual(log_mock.await_count, 2)
        self.assertTrue(
            any(call.kwargs.get("kind") == "skill_invocation" for call in log_mock.await_args_list),
            "Expected a skill_invocation usage event",
        )


class TestDelegationUsageEvents(unittest.IsolatedAsyncioTestCase):
    async def test_log_delegation_best_effort_awaits_usage_event_service(self):
        # supervisor imports langchain at module import time, but this unit test
        # environment doesn't install langchain. Stub it so we can import the
        # module and test our helper in isolation.
        if "langchain" not in sys.modules or "langchain_core" not in sys.modules:
            import types

            langchain = types.ModuleType("langchain")
            agents = types.ModuleType("langchain.agents")

            def create_agent(*args, **kwargs):
                raise RuntimeError("create_agent should not be called in this test")

            agents.create_agent = create_agent
            langchain.agents = agents

            langchain_core = types.ModuleType("langchain_core")
            callbacks = types.ModuleType("langchain_core.callbacks")
            language_models = types.ModuleType("langchain_core.language_models")
            tools = types.ModuleType("langchain_core.tools")

            class BaseCallbackHandler:  # pragma: no cover
                pass

            class BaseChatModel:  # pragma: no cover
                pass

            class StructuredTool:  # pragma: no cover
                @classmethod
                def from_function(cls, **kwargs):
                    return object()

            callbacks.BaseCallbackHandler = BaseCallbackHandler
            language_models.BaseChatModel = BaseChatModel
            tools.StructuredTool = StructuredTool

            langchain_core.callbacks = callbacks
            langchain_core.language_models = language_models
            langchain_core.tools = tools

            sys.modules["langchain"] = langchain
            sys.modules["langchain.agents"] = agents
            sys.modules["langchain_core"] = langchain_core
            sys.modules["langchain_core.callbacks"] = callbacks
            sys.modules["langchain_core.language_models"] = language_models
            sys.modules["langchain_core.tools"] = tools

        from app.llm.langgraph import supervisor

        self.assertTrue(
            hasattr(supervisor, "_log_delegation_best_effort"),
            "Expected app.llm.langgraph.supervisor._log_delegation_best_effort to exist",
        )

        with patch(
            "app.llm.langgraph.supervisor.log_usage_event_best_effort", new_callable=AsyncMock
        ) as log_mock:
            await supervisor._log_delegation_best_effort(
                user_id="u1",
                conversation_id="c1",
                agent_id="a1",
                delegated_agent_id="w1",
                delegated_agent_name="Worker",
                status="ok",
                meta={"durationMs": 123},
            )

        log_mock.assert_awaited_once_with(
            user_id="u1",
            kind="delegation",
            target_type="agent",
            name="Worker",
            target_id="w1",
            conversation_id="c1",
            agent_id="a1",
            status="ok",
            meta={"durationMs": 123},
        )


class TestWorkflowRunUsageEvents(unittest.IsolatedAsyncioTestCase):
    async def test_log_workflow_run_best_effort_awaits_usage_event_service(self):
        # workflow_service imports prisma + apscheduler transitively at module import time,
        # but this unit test environment doesn't install those dependencies. Stub them so
        # we can import the module and test our helper in isolation.
        if "prisma" not in sys.modules or not hasattr(sys.modules.get("prisma"), "Prisma"):
            import types

            prisma_mod = types.ModuleType("prisma")
            prisma_mod.__path__ = []  # treat as package for prisma.models imports
            prisma_models = types.ModuleType("prisma.models")

            class Prisma:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            prisma_mod.Prisma = Prisma
            prisma_models.Secret = type("Secret", (), {})
            sys.modules["prisma"] = prisma_mod
            sys.modules["prisma.models"] = prisma_models

        if "apscheduler" not in sys.modules:
            import types

            apscheduler = types.ModuleType("apscheduler")
            schedulers = types.ModuleType("apscheduler.schedulers")
            asyncio_sched = types.ModuleType("apscheduler.schedulers.asyncio")
            triggers = types.ModuleType("apscheduler.triggers")
            cron_triggers = types.ModuleType("apscheduler.triggers.cron")

            class AsyncIOScheduler:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

                def add_job(self, *args, **kwargs):
                    pass

                def start(self, *args, **kwargs):
                    pass

                def shutdown(self, *args, **kwargs):
                    pass

                def remove_job(self, *args, **kwargs):
                    pass

            class CronTrigger:  # pragma: no cover
                @classmethod
                def from_crontab(cls, *args, **kwargs):
                    return object()

            asyncio_sched.AsyncIOScheduler = AsyncIOScheduler
            cron_triggers.CronTrigger = CronTrigger

            apscheduler.schedulers = schedulers
            schedulers.asyncio = asyncio_sched
            apscheduler.triggers = triggers
            triggers.cron = cron_triggers

            sys.modules["apscheduler"] = apscheduler
            sys.modules["apscheduler.schedulers"] = schedulers
            sys.modules["apscheduler.schedulers.asyncio"] = asyncio_sched
            sys.modules["apscheduler.triggers"] = triggers
            sys.modules["apscheduler.triggers.cron"] = cron_triggers

        if "croniter" not in sys.modules:
            import types

            croniter_mod = types.ModuleType("croniter")

            def croniter(*args, **kwargs):  # pragma: no cover
                raise RuntimeError("croniter should not be called in this test")

            croniter_mod.croniter = croniter
            sys.modules["croniter"] = croniter_mod

        if "pydantic_settings" not in sys.modules:
            import types

            pydantic_settings = types.ModuleType("pydantic_settings")

            class BaseSettings:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            pydantic_settings.BaseSettings = BaseSettings
            pydantic_settings.SettingsConfigDict = dict
            sys.modules["pydantic_settings"] = pydantic_settings

        from app.services import workflow_service

        self.assertTrue(
            hasattr(workflow_service, "_log_workflow_run_best_effort"),
            "Expected app.services.workflow_service._log_workflow_run_best_effort to exist",
        )

        with patch(
            "app.services.workflow_service.log_usage_event_best_effort", new_callable=AsyncMock
        ) as log_mock:
            await workflow_service._log_workflow_run_best_effort(
                user_id="u1",
                workflow_id="w1",
                workflow_name="Workflow",
                status="ok",
                meta={"durationMs": 123},
            )

        log_mock.assert_awaited_once_with(
            user_id="u1",
            kind="workflow_run",
            target_type="workflow",
            name="Workflow",
            target_id="w1",
            conversation_id=None,
            agent_id=None,
            status="ok",
            meta={"durationMs": 123},
        )


class TestCronJobRunUsageEvents(unittest.IsolatedAsyncioTestCase):
    async def test_log_cron_job_run_best_effort_awaits_usage_event_service(self):
        # cron_service imports apscheduler at module import time, but this unit test
        # environment doesn't install it. Stub it so we can import the module.
        if "prisma" not in sys.modules or not hasattr(sys.modules.get("prisma"), "Prisma"):
            import types

            prisma_mod = types.ModuleType("prisma")
            prisma_mod.__path__ = []  # treat as package for prisma.models imports
            prisma_models = types.ModuleType("prisma.models")

            class Prisma:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            prisma_mod.Prisma = Prisma
            prisma_models.Secret = type("Secret", (), {})
            sys.modules["prisma"] = prisma_mod
            sys.modules["prisma.models"] = prisma_models

        if "apscheduler" not in sys.modules:
            import types

            apscheduler = types.ModuleType("apscheduler")
            schedulers = types.ModuleType("apscheduler.schedulers")
            asyncio_sched = types.ModuleType("apscheduler.schedulers.asyncio")
            triggers = types.ModuleType("apscheduler.triggers")
            cron_triggers = types.ModuleType("apscheduler.triggers.cron")

            class AsyncIOScheduler:  # pragma: no cover
                def __init__(self, *args, **kwargs):
                    pass

            class CronTrigger:  # pragma: no cover
                @classmethod
                def from_crontab(cls, *args, **kwargs):
                    return object()

            asyncio_sched.AsyncIOScheduler = AsyncIOScheduler
            cron_triggers.CronTrigger = CronTrigger

            apscheduler.schedulers = schedulers
            schedulers.asyncio = asyncio_sched
            apscheduler.triggers = triggers
            triggers.cron = cron_triggers

            sys.modules["apscheduler"] = apscheduler
            sys.modules["apscheduler.schedulers"] = schedulers
            sys.modules["apscheduler.schedulers.asyncio"] = asyncio_sched
            sys.modules["apscheduler.triggers"] = triggers
            sys.modules["apscheduler.triggers.cron"] = cron_triggers

        if "croniter" not in sys.modules:
            import types

            croniter_mod = types.ModuleType("croniter")

            def croniter(*args, **kwargs):  # pragma: no cover
                raise RuntimeError("croniter should not be called in this test")

            croniter_mod.croniter = croniter
            sys.modules["croniter"] = croniter_mod

        from app.services import cron_service

        self.assertTrue(
            hasattr(cron_service, "_log_cron_job_run_best_effort"),
            "Expected app.services.cron_service._log_cron_job_run_best_effort to exist",
        )

        with patch(
            "app.services.cron_service.log_usage_event_best_effort", new_callable=AsyncMock
        ) as log_mock:
            await cron_service._log_cron_job_run_best_effort(
                user_id="u1",
                cron_job_id="cj1",
                cron_job_name="Cron Job",
                status="error",
                meta={"durationMs": 456},
            )

        log_mock.assert_awaited_once_with(
            user_id="u1",
            kind="cron_job_run",
            target_type="cronJob",
            name="Cron Job",
            target_id="cj1",
            conversation_id=None,
            agent_id=None,
            status="error",
            meta={"durationMs": 456},
        )


if __name__ == "__main__":
    unittest.main()
