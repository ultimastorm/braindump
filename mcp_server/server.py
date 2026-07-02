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

from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_server.handlers import (
    task_store_list,
    task_store_list_due_today,
    task_store_save,
    task_store_update,
)

mcp = FastMCP(
    "braindump-tasks",
    instructions=(
        "BrainDump task persistence tools. All calls require session_id and user_id "
        "from the active agent session."
    ),
)


@mcp.tool()
def task_store_save_tool(
    session_id: str,
    user_id: str,
    plan: dict[str, Any],
) -> dict[str, Any]:
    """Write or replace all tasks from a validated BrainDump plan."""
    return task_store_save(session_id, user_id, plan)


@mcp.tool()
def task_store_list_tool(session_id: str, user_id: str) -> list[dict[str, Any]]:
    """List all tasks persisted for a session."""
    return task_store_list(session_id, user_id)


@mcp.tool()
def task_store_update_tool(
    session_id: str,
    user_id: str,
    task_id: str,
    status: str,
) -> dict[str, Any]:
    """Update a task status (for example, mark it done)."""
    return task_store_update(session_id, user_id, task_id, status)


@mcp.tool()
def task_store_list_due_today_tool(
    session_id: str,
    user_id: str,
) -> list[dict[str, Any]]:
    """Return pending tasks due on or before today."""
    return task_store_list_due_today(session_id, user_id)


if __name__ == "__main__":
    mcp.run()
