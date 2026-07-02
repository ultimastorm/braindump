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

import os

os.environ.setdefault("BRAINDUMP_TASK_STORE", "memory")
os.environ.setdefault("BRAINDUMP_USE_MCP", "true")

from datetime import date

from app.braindump_agent.mcp_client import call_mcp_tool
from app.braindump_agent.models import Plan, PlanPhases, Task
from app.braindump_agent.task_store import reset_task_store


def test_mcp_client_calls_task_store_save_tool() -> None:
    reset_task_store()
    plan = Plan(
        phases=PlanPhases(today=["Dentist"], this_week=[], later=[]),
        tasks=[Task(id="dentist", title="Dentist", due_date=date.today())],
    )

    result = call_mcp_tool(
        "task_store_save_tool",
        {
            "session_id": "mcp-session",
            "user_id": "mcp-user",
            "plan": plan.model_dump(mode="json"),
        },
    )

    assert result["saved"] == 1
    listed = call_mcp_tool(
        "task_store_list_tool",
        {"session_id": "mcp-session", "user_id": "mcp-user"},
    )
    assert len(listed) == 1
    assert listed[0]["id"] == "dentist"
