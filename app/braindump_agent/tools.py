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

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

from app.braindump_agent.mcp_tools import get_task_mcp_toolset
from app.braindump_agent.models import Plan, TaskStatus
from app.braindump_agent.task_store import get_task_store


def task_store_save(plan: Plan | dict[str, Any], tool_context: ToolContext) -> dict[str, Any]:
    """Write or replace all tasks from a validated plan in Firestore."""
    validated = Plan.model_validate(plan) if isinstance(plan, dict) else plan
    return get_task_store().save_plan(
        session_id=tool_context.session.id,
        user_id=tool_context.session.user_id,
        plan=validated,
    )


def task_store_list(tool_context: ToolContext) -> list[dict[str, Any]]:
    """List all tasks persisted for the current session."""
    tasks = get_task_store().list_tasks(
        session_id=tool_context.session.id,
        user_id=tool_context.session.user_id,
    )
    return [task.model_dump(mode="json") for task in tasks]


def task_store_update(
    task_id: str,
    status: TaskStatus,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Update a task status (for example, mark it done)."""
    task = get_task_store().update_task(
        session_id=tool_context.session.id,
        task_id=task_id,
        status=status,
        user_id=tool_context.session.user_id,
    )
    return task.model_dump(mode="json")


task_store_save_tool = FunctionTool(task_store_save)
task_store_list_tool = FunctionTool(task_store_list)
task_store_update_tool = FunctionTool(task_store_update)

TOOLS = [
    task_store_save_tool,
    task_store_list_tool,
    task_store_update_tool,
]

MCP_TOOLSET = get_task_mcp_toolset()
