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

from datetime import date

from app.braindump_agent.models import Plan, PlanPhases, Task, TaskStatus
from app.braindump_agent.task_store import get_task_store, reset_task_store
from mcp_server.handlers import (
    task_store_list,
    task_store_list_due_today,
    task_store_save,
    task_store_update,
)


def _sample_plan() -> Plan:
    return Plan(
        phases=PlanPhases(today=["Call landlord"], this_week=[], later=[]),
        tasks=[
            Task(id="call_landlord", title="Call landlord", due_date=date.today()),
            Task(id="renew_passport", title="Renew passport"),
        ],
    )


def test_mcp_handlers_save_and_list() -> None:
    reset_task_store()
    plan = _sample_plan()
    result = task_store_save("sess-1", "user-1", plan.model_dump(mode="json"))
    assert result["saved"] == 2

    tasks = task_store_list("sess-1", "user-1")
    assert len(tasks) == 2
    assert {task["id"] for task in tasks} == {"call_landlord", "renew_passport"}


def test_mcp_handlers_update_and_due_today() -> None:
    reset_task_store()
    plan = _sample_plan()
    task_store_save("sess-2", "user-2", plan.model_dump(mode="json"))

    updated = task_store_update("sess-2", "user-2", "call_landlord", TaskStatus.DONE.value)
    assert updated["status"] == TaskStatus.DONE.value

    due_today = task_store_list_due_today("sess-2", "user-2")
    assert due_today == []

    stored = get_task_store().list_tasks("sess-2", user_id="user-2")
    assert len(stored) == 2
