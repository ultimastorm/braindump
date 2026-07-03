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

from models import Task


def _task_to_json(task: Task) -> dict:
    status = task.status.value if hasattr(task.status, "value") else task.status
    return {
        "id": task.id,
        "title": task.title,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "status": status,
        "category": task.category,
        "phase": task.phase,
        "assumed_date": task.assumed_date,
    }


def tasks_to_plan_view(
    tasks: list[Task],
    dependencies: list[dict] | None = None,
) -> dict:
    """Rebuild a plan-shaped payload from persisted Firestore tasks."""
    phases: dict[str, list[str]] = {
        "today": [],
        "this_week": [],
        "later": [],
    }
    for task in tasks:
        phase = task.phase if task.phase in phases else "later"
        if task.title not in phases[phase]:
            phases[phase].append(task.title)

    return {
        "phases": phases,
        "dependencies": dependencies or [],
        "tasks": [_task_to_json(task) for task in tasks],
    }
