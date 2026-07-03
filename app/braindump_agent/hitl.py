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

import os
from collections.abc import Generator
from datetime import date
from typing import Any

from google.adk.agents.context import Context
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.workflow import node

from app.braindump_agent.models import Plan, Task

_OK = "ok"
_ERROR = "error"
_VAGUE_HINTS = ("sometime", "maybe", "when you can", "tbd", "soon", "eventually")


def interrupt_id_for_task(task_id: str) -> str:
    return f"clarify_{task_id}"


def pending_clarifications(plan: Plan) -> list[Task]:
    """Return tasks that still need a user-confirmed due date."""
    pending: list[Task] = []
    for task in plan.tasks:
        if task.needs_clarification:
            pending.append(task)
            continue
        if task.due_date is None and _looks_ambiguous(task.title):
            pending.append(task)
    return pending


def _looks_ambiguous(title: str) -> bool:
    lowered = title.lower()
    return any(hint in lowered for hint in _VAGUE_HINTS)


def apply_clarifications(plan: Plan, resume_inputs: dict[str, Any]) -> Plan:
    """Merge user-provided dates into a draft plan."""
    pending_ids = {task.id for task in pending_clarifications(plan)}
    updated_tasks: list[Task] = []
    for task in plan.tasks:
        if task.id not in pending_ids:
            updated_tasks.append(task)
            continue

        response = resume_inputs.get(interrupt_id_for_task(task.id))
        if response is None:
            updated_tasks.append(task)
            continue

        if isinstance(response, dict) and response.get("skipped"):
            updated_tasks.append(
                task.model_copy(
                    update={"needs_clarification": False, "assumed_date": False}
                )
            )
            continue

        due_raw = None
        if isinstance(response, dict):
            due_raw = response.get("due_date") or response.get("result")
        elif isinstance(response, str):
            due_raw = response

        if not due_raw:
            updated_tasks.append(task)
            continue

        try:
            parsed_due = date.fromisoformat(str(due_raw))
        except ValueError as exc:
            raise ValueError(
                f"Invalid due date '{due_raw}'. Use YYYY-MM-DD."
            ) from exc

        updated_tasks.append(
            task.model_copy(
                update={
                    "due_date": parsed_due,
                    "needs_clarification": False,
                    "assumed_date": False,
                }
            )
        )

    return plan.model_copy(update={"tasks": updated_tasks})


@node(rerun_on_resume=True)
def clarify_ambiguous_dates(
    ctx: Context, node_input: Plan
) -> Generator[RequestInput | Event, None, None]:
    """Pause for user-confirmed dates on ambiguous tasks before persistence."""
    if os.environ.get("BRAINDUMP_SKIP_HITL", "false").lower() in {"1", "true", "yes"}:
        yield Event(output=node_input, route=_OK)
        return

    pending = pending_clarifications(node_input)
    if not pending:
        yield Event(output=node_input, route=_OK)
        return

    resume_inputs = ctx.resume_inputs or {}
    for task in pending:
        interrupt_id = interrupt_id_for_task(task.id)
        if interrupt_id not in resume_inputs:
            yield RequestInput(
                interrupt_id=interrupt_id,
                message=(
                    f"When should '{task.title}' be done? "
                    "Reply with a date (YYYY-MM-DD) or skip."
                ),
                payload={"task_id": task.id, "task_title": task.title},
            )
            return

    try:
        resolved = apply_clarifications(node_input, resume_inputs)
    except ValueError as exc:
        yield Event(output=str(exc), route=_ERROR)
        return

    yield Event(output=resolved, route=_OK)
