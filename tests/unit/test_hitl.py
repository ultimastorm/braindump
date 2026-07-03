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

import pytest

from app.braindump_agent.hitl import (
    apply_clarifications,
    interrupt_id_for_task,
    pending_clarifications,
)
from app.braindump_agent.models import Plan, PlanPhases, Task


def test_pending_clarifications_flags_explicit_and_vague_tasks() -> None:
    plan = Plan(
        phases=PlanPhases(later=["dentist sometime", "renew passport"]),
        tasks=[
            Task(id="dentist", title="dentist sometime", needs_clarification=True),
            Task(id="passport", title="renew passport", due_date=date.today()),
            Task(id="call_mom", title="call mom maybe"),
        ],
    )

    pending = pending_clarifications(plan)
    assert {task.id for task in pending} == {"dentist", "call_mom"}


def test_apply_clarifications_merges_resume_inputs() -> None:
    plan = Plan(
        phases=PlanPhases(later=["dentist sometime"]),
        tasks=[Task(id="dentist", title="dentist sometime", needs_clarification=True)],
    )
    resolved = apply_clarifications(
        plan,
        {interrupt_id_for_task("dentist"): {"due_date": "2026-08-01"}},
    )

    dentist = resolved.tasks[0]
    assert dentist.due_date == date(2026, 8, 1)
    assert dentist.needs_clarification is False


def test_apply_clarifications_rejects_invalid_due_date() -> None:
    plan = Plan(
        phases=PlanPhases(later=["dentist sometime"]),
        tasks=[Task(id="dentist", title="dentist sometime", needs_clarification=True)],
    )

    with pytest.raises(ValueError, match="Invalid due date 'not-a-date'"):
        apply_clarifications(
            plan,
            {interrupt_id_for_task("dentist"): {"due_date": "not-a-date"}},
        )
