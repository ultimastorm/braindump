# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from __future__ import annotations

import asyncio
import json
import logging
import os
from concurrent import futures
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.braindump_agent.models import Plan
from app.braindump_agent.task_store import get_task_store

logger = logging.getLogger("braindump_agent.mcp_client")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SERVER_SCRIPT = PROJECT_ROOT / "mcp_server" / "server.py"


def use_mcp() -> bool:
    return os.environ.get("BRAINDUMP_USE_MCP", "true").lower() not in {
        "0",
        "false",
        "no",
    }


def _uses_memory_store() -> bool:
    return os.environ.get("BRAINDUMP_TASK_STORE", "firestore").lower() == "memory"


def _server_params() -> StdioServerParameters:
    env = os.environ.copy()
    env.setdefault("PYTHONPATH", str(PROJECT_ROOT))
    return StdioServerParameters(
        command="uv",
        args=["run", "python", str(SERVER_SCRIPT)],
        env=env,
    )


def _parse_tool_result(result: Any) -> Any:
    if result.isError:
        message = result.content[0].text if result.content else "Unknown MCP error"
        raise RuntimeError(message)

    if not result.content:
        return None

    text_blocks = [block.text for block in result.content if hasattr(block, "text")]
    if not text_blocks:
        return None

    payload = text_blocks[-1]
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        return payload


def _handler_map() -> dict[str, Any]:
    from mcp_server.handlers import (
        task_store_list,
        task_store_list_due_today,
        task_store_save,
        task_store_update,
    )

    return {
        "task_store_save_tool": task_store_save,
        "task_store_list_tool": task_store_list,
        "task_store_update_tool": task_store_update,
        "task_store_list_due_today_tool": task_store_list_due_today,
    }


def _dispatch_inprocess(tool_name: str, arguments: dict[str, Any]) -> Any:
    handler = _handler_map().get(tool_name)
    if handler is None:
        raise ValueError(f"Unknown MCP tool: {tool_name}")
    return handler(**arguments)


async def _call_tool_async(tool_name: str, arguments: dict[str, Any]) -> Any:
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments)
            return _parse_tool_result(result)


def _run_async(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with futures.ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


def call_mcp_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
    if _uses_memory_store():
        return _dispatch_inprocess(tool_name, arguments)
    return _run_async(_call_tool_async(tool_name, arguments))


def save_plan_via_mcp(session_id: str, user_id: str, plan: Plan) -> dict[str, Any]:
    """Persist a plan through the MCP task server, with direct-store fallback."""
    if not use_mcp():
        return get_task_store().save_plan(
            session_id=session_id,
            user_id=user_id,
            plan=plan,
        )

    try:
        return call_mcp_tool(
            "task_store_save_tool",
            {
                "session_id": session_id,
                "user_id": user_id,
                "plan": plan.model_dump(mode="json"),
            },
        )
    except Exception as exc:
        logger.warning("MCP save failed, falling back to direct task store: %s", exc)
        return get_task_store().save_plan(
            session_id=session_id,
            user_id=user_id,
            plan=plan,
        )
