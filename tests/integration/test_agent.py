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

from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.braindump_agent.agent import root_agent
from app.braindump_agent.task_store import get_task_store, reset_task_store

BRAIN_DUMP = (
    "renew passport, book flights to Japan in April, call dentist, "
    "file taxes before April 15"
)


def _run_brain_dump(user_id: str = "test_user") -> tuple[list, str]:
    reset_task_store()
    session_service = InMemorySessionService()
    session = session_service.create_session_sync(user_id=user_id, app_name="test")
    runner = Runner(agent=root_agent, session_service=session_service, app_name="test")
    message = types.Content(
        role="user",
        parts=[types.Part.from_text(text=BRAIN_DUMP)],
    )
    events = list(
        runner.run(
            new_message=message,
            user_id=user_id,
            session_id=session.id,
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        )
    )
    return events, session.id


def test_agent_stream() -> None:
    """Integration test: brain dump produces a formatted plan response."""
    events, _session_id = _run_brain_dump()

    assert len(events) > 0, "Expected at least one event"

    has_plan_summary = False
    for event in events:
        if (
            event.content
            and event.content.parts
            and any(
                part.text and "Your BrainDump plan" in part.text
                for part in event.content.parts
            )
        ):
            has_plan_summary = True
            break
    assert has_plan_summary, "Expected a formatted BrainDump plan response"


def test_agent_plan_has_tasks_and_persists() -> None:
    """Integration test: structured plan output and task store persistence."""
    events, session_id = _run_brain_dump(user_id="integration_user")

    plan_output = None
    for event in reversed(events):
        if isinstance(event.output, dict) and "tasks" in event.output:
            plan_output = event.output
            break

    assert plan_output is not None, "Expected structured plan in event output"
    assert len(plan_output["tasks"]) >= 3, "Expected multiple extracted tasks"
    assert "phases" in plan_output

    stored = get_task_store().list_tasks(session_id, user_id="integration_user")
    assert len(stored) == len(plan_output["tasks"])
    assert any("passport" in task.title.lower() for task in stored)
