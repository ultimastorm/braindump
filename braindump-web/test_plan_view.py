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

from plan_view import tasks_to_plan_view
from models import Task, TaskStatus


def test_tasks_to_plan_view_groups_by_phase() -> None:
    tasks = [
        Task(id="a", title="Call landlord", phase="today", due_date=date.today()),
        Task(id="b", title="Renew passport", phase="later"),
    ]

    plan = tasks_to_plan_view(tasks)

    assert plan["phases"]["today"] == ["Call landlord"]
    assert plan["phases"]["later"] == ["Renew passport"]
    assert len(plan["tasks"]) == 2
    assert plan["dependencies"] == []


def test_tasks_to_plan_view_includes_dependencies() -> None:
    tasks = [
        Task(id="renew_passport", title="Renew passport", phase="this_week"),
        Task(id="visit_dubai", title="Visit Dubai", phase="this_week"),
    ]
    dependencies = [
        {
            "from": "renew_passport",
            "to": "visit_dubai",
            "reason": "Need a valid passport before international travel.",
        }
    ]

    plan = tasks_to_plan_view(tasks, dependencies)

    assert plan["dependencies"] == dependencies
