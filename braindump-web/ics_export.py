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

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from models import Task, TaskStatus


def _escape_ics_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _format_ics_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def tasks_to_ics(tasks: list[Task]) -> str:
    """Build an iCalendar file from tasks that have due dates."""
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//BrainDump//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]

    for task in tasks:
        if task.due_date is None or task.status == TaskStatus.DONE:
            continue

        uid = f"{task.id}-{uuid4()}@braindump"
        summary = _escape_ics_text(task.title)
        description_parts = [f"BrainDump task: {task.title}"]
        if task.assumed_date:
            description_parts.append("Assumed due date")
        if task.phase:
            description_parts.append(f"Phase: {task.phase}")
        description = _escape_ics_text(" | ".join(description_parts))
        start = _format_ics_date(task.due_date)
        end = _format_ics_date(task.due_date + timedelta(days=1))

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{now}",
                f"DTSTART;VALUE=DATE:{start}",
                f"DTEND;VALUE=DATE:{end}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{description}",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
