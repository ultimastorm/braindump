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

from ics_export import tasks_to_ics
from models import Task, TaskStatus


def test_tasks_to_ics_includes_dated_pending_tasks_only() -> None:
    ics = tasks_to_ics(
        [
            Task(id="a", title="Taxes", due_date=date(2026, 4, 15)),
            Task(id="b", title="Done item", due_date=date(2026, 4, 1), status=TaskStatus.DONE),
            Task(id="c", title="No date"),
        ]
    )

    assert "BEGIN:VCALENDAR" in ics
    assert "SUMMARY:Taxes" in ics
    assert "DTSTART;VALUE=DATE:20260415" in ics
    assert "Done item" not in ics
    assert "No date" not in ics
