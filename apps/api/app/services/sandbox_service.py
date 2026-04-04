from __future__ import annotations

import asyncio
from pathlib import Path

import anyio
import docker
from docker.errors import ImageNotFound, NotFound as ContainerNotFound

from app.core.settings import settings

WORKSPACE_ROOT = Path("data/workspace")


def _container_name(user_id: str) -> str:
    safe_id = user_id.replace("/", "_").replace("\\", "_")
    return f"sandbox-{safe_id}"


def _get_client() -> docker.DockerClient:
    return docker.from_env()


def _ensure_sandbox_sync(user_id: str) -> str:
    """Find or create a persistent sandbox container for the user. Returns container ID."""
    client = _get_client()
    name = _container_name(user_id)

    try:
        container = client.containers.get(name)
        if container.status != "running":
            container.start()
        return container.id  # type: ignore[no-any-return]
    except ContainerNotFound:
        pass

    # Verify the image exists locally before running — avoids an attempted registry pull
    try:
        client.images.get(settings.SANDBOX_IMAGE)
    except ImageNotFound:
        raise RuntimeError(
            f"Sandbox image '{settings.SANDBOX_IMAGE}' not found locally. "
            "Build it with: docker build -t clawbot-sandbox:latest -f infra/Dockerfile.sandbox ."
        )

    # Ensure per-user workspace directory exists and get its absolute path for bind mount
    safe_id = user_id.replace("/", "_").replace("\\", "_")
    workspace_path = (WORKSPACE_ROOT / safe_id).resolve()
    workspace_path.mkdir(parents=True, exist_ok=True)

    container = client.containers.create(
        image=settings.SANDBOX_IMAGE,
        name=name,
        stdin_open=True,
        tty=False,
        working_dir="/workspace",
        mem_limit="512m",
        nano_cpus=1_000_000_000,  # 1 CPU
        network_mode="bridge",
        labels={"managed-by": "clawbot", "user-id": user_id},
        volumes={str(workspace_path): {"bind": "/workspace", "mode": "rw"}},
    )
    container.start()
    return container.id  # type: ignore[no-any-return]


def _exec_sync(
    user_id: str,
    command: str,
    timeout: int,
    env: list[str] | None = None,
) -> dict[str, object]:
    """Run a command in the user's sandbox container."""
    client = _get_client()
    name = _container_name(user_id)

    try:
        container = client.containers.get(name)
    except ContainerNotFound:
        _ensure_sandbox_sync(user_id)
        container = client.containers.get(name)

    if container.status != "running":
        container.start()

    exec_result = container.exec_run(
        cmd=["bash", "-c", command],
        workdir="/workspace",
        demux=True,
        environment=env,
    )

    exit_code: int = exec_result.exit_code
    raw_stdout: bytes = exec_result.output[0] or b"" if exec_result.output else b""
    raw_stderr: bytes = exec_result.output[1] or b"" if exec_result.output else b""

    max_out = settings.SANDBOX_MAX_OUTPUT
    stdout = raw_stdout[:max_out].decode("utf-8", errors="replace")
    stderr = raw_stderr[:max_out].decode("utf-8", errors="replace")

    truncated = len(raw_stdout) > max_out or len(raw_stderr) > max_out

    result: dict[str, object] = {
        "exitCode": exit_code,
        "stdout": stdout,
        "stderr": stderr,
    }
    if truncated:
        result["truncated"] = True

    return result


def _stop_sandbox_sync(user_id: str) -> bool:
    """Stop and remove a user's sandbox container."""
    client = _get_client()
    name = _container_name(user_id)

    try:
        container = client.containers.get(name)
        container.stop(timeout=5)
        container.remove(force=True)
        return True
    except ContainerNotFound:
        return False


async def ensure_sandbox(user_id: str) -> str:
    """Async wrapper: find or create sandbox container."""
    from app.services.execution_logger import execution_logger

    span = await execution_logger.log(
        event_type="SANDBOX_INIT",
        content={"user_id": user_id},
    )
    try:
        result = await anyio.to_thread.run_sync(lambda: _ensure_sandbox_sync(user_id))
        await execution_logger.log(
            event_type="SANDBOX_INIT",
            parent_span_id=span,
            content={"user_id": user_id, "status": "success"},
        )
        return result
    except Exception as exc:
        await execution_logger.log(
            event_type="ERROR",
            parent_span_id=span,
            content={
                "error": str(exc),
                "errorType": type(exc).__name__,
                "context": {"user_id": user_id, "operation": "ensure_sandbox"},
            },
        )
        raise


async def exec_in_sandbox(
    user_id: str,
    command: str,
    timeout: int | None = None,
    env: list[str] | None = None,
) -> dict[str, object]:
    """Async wrapper: run command in sandbox with timeout."""
    from app.services.execution_logger import execution_logger

    t = timeout if timeout is not None else settings.SANDBOX_TIMEOUT

    span = await execution_logger.log(
        event_type="SANDBOX_EXEC",
        content={"user_id": user_id, "command": command[:200], "timeout": t},
    )
    try:
        result = await asyncio.wait_for(
            anyio.to_thread.run_sync(lambda: _exec_sync(user_id, command, t, env=env)),
            timeout=t,
        )
        await execution_logger.log(
            event_type="SANDBOX_EXEC",
            parent_span_id=span,
            content={
                "user_id": user_id,
                "command": command[:200],
                "exitCode": result.get("exitCode"),
                "timedOut": result.get("timedOut", False),
            },
        )
        return result
    except asyncio.TimeoutError:
        await execution_logger.log(
            event_type="ERROR",
            parent_span_id=span,
            content={
                "error": f"Command timed out after {t} seconds.",
                "errorType": "TimeoutError",
                "context": {"user_id": user_id, "command": command[:200], "timeout": t},
            },
        )
        return {
            "exitCode": -1,
            "stdout": "",
            "stderr": f"Command timed out after {t} seconds.",
            "timedOut": True,
        }


async def stop_sandbox(user_id: str) -> bool:
    """Async wrapper: stop and remove sandbox container."""
    return await anyio.to_thread.run_sync(lambda: _stop_sandbox_sync(user_id))
