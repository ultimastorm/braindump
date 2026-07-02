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

from app.braindump_agent.models import Plan, TaskStatus
from app.braindump_agent.task_store import get_task_store


def task_store_save(session_id: str, user_id: str, plan: dict[str, Any]) -> dict[str, Any]:
    """Write or replace all tasks from a validated plan."""
    validated = Plan.model_validate(plan)
    return get_task_store().save_plan(
        session_id=session_id,
        user_id=user_id,
        plan=validated,
    )


def task_store_list(session_id: str, user_id: str) -> list[dict[str, Any]]:
    """List all tasks for a session."""
    tasks = get_task_store().list_tasks(session_id=session_id, user_id=user_id)
    return [task.model_dump(mode="json") for task in tasks]


def task_store_update(
    session_id: str,
    user_id: str,
    task_id: str,
    status: str,
) -> dict[str, Any]:
    """Update a task status (for example, mark it done)."""
    task = get_task_store().update_task(
        session_id=session_id,
        task_id=task_id,
        status=TaskStatus(status),
        user_id=user_id,
    )
    return task.model_dump(mode="json")


def task_store_list_due_today(session_id: str, user_id: str) -> list[dict[str, Any]]:
    """Return pending tasks due on or before today."""
    tasks = get_task_store().list_due_today(session_id=session_id, user_id=user_id)
    return [task.model_dump(mode="json") for task in tasks]
