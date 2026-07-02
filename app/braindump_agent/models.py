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
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"


class Task(BaseModel):
    """A single life-admin task extracted from a brain dump."""

    id: str
    title: str
    due_date: date | None = None
    status: TaskStatus = TaskStatus.PENDING
    category: str | None = None
    phase: str | None = None
    assumed_date: bool = False
    needs_clarification: bool = False


class TaskDependency(BaseModel):
    """Directed edge: from_task must be completed before to_task."""

    model_config = ConfigDict(populate_by_name=True)

    from_task: str = Field(alias="from")
    to_task: str = Field(alias="to")
    reason: str | None = None


class PlanPhases(BaseModel):
    """Task titles grouped by scheduling horizon."""

    today: list[str] = Field(default_factory=list)
    this_week: list[str] = Field(default_factory=list)
    later: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    """Structured output of the brain-dump planning pipeline."""

    phases: PlanPhases
    dependencies: list[TaskDependency] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)
