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

import pytest

from app.braindump_agent.models import Plan, PlanPhases, Task, TaskDependency
from app.braindump_agent.validators import (
    DependencyCycleError,
    find_cycle_path,
    validate_plan,
)


def test_find_cycle_path_detects_cycle() -> None:
    edges = [("a", "b"), ("b", "c"), ("c", "a")]
    cycle = find_cycle_path(edges)
    assert cycle is not None
    assert cycle[0] == cycle[-1]


def test_validate_plan_rejects_empty_tasks() -> None:
    plan = Plan(phases=PlanPhases(), tasks=[])
    with pytest.raises(ValueError, match="couldn't find any actionable tasks"):
        validate_plan(plan)


def test_validate_plan_rejects_unknown_dependency_task() -> None:
    plan = Plan(
        phases=PlanPhases(),
        tasks=[Task(id="a", title="Task A")],
        dependencies=[TaskDependency.model_validate({"from": "a", "to": "missing"})],
    )
    with pytest.raises(ValueError, match="Unknown dependency target"):
        validate_plan(plan)


def test_validate_plan_rejects_cycles() -> None:
    plan = Plan(
        phases=PlanPhases(),
        tasks=[
            Task(id="a", title="A"),
            Task(id="b", title="B"),
        ],
        dependencies=[
            TaskDependency.model_validate({"from": "a", "to": "b"}),
            TaskDependency.model_validate({"from": "b", "to": "a"}),
        ],
    )
    with pytest.raises(DependencyCycleError):
        validate_plan(plan)
