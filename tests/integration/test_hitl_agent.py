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
os.environ.setdefault("BRAINDUMP_USE_MCP", "false")

from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.workflow.utils._workflow_hitl_utils import (
    REQUEST_INPUT_FUNCTION_CALL_NAME,
    create_request_input_response,
)
from google.genai import types

from app.braindump_agent.agent import root_agent
from app.braindump_agent.task_store import get_task_store, reset_task_store


def _find_request_input(events: list) -> tuple[str | None, str | None]:
    for event in events:
        for part in (event.content.parts if event.content else []) or []:
            if (
                part.function_call
                and part.function_call.name == REQUEST_INPUT_FUNCTION_CALL_NAME
            ):
                return part.function_call.id, part.function_call.args.get("message")
    return None, None


def test_hitl_pause_and_resume_for_ambiguous_dentist() -> None:
    reset_task_store()
    session_service = InMemorySessionService()
    session = session_service.create_session_sync(
        user_id="hitl_user", app_name="test_hitl"
    )
    runner = Runner(
        agent=root_agent,
        session_service=session_service,
        app_name="test_hitl",
    )
    message = types.Content(
        role="user",
        parts=[types.Part.from_text(text="dentist sometime, renew passport today")],
    )
    first_events = list(
        runner.run(
            new_message=message,
            user_id="hitl_user",
            session_id=session.id,
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        )
    )

    interrupt_id, question = _find_request_input(first_events)
    assert interrupt_id is not None
    assert question is not None
    assert "dentist" in question.lower()

    resume_message = types.Content(
        role="user",
        parts=[
            create_request_input_response(
                interrupt_id,
                {"due_date": "2026-08-15"},
            )
        ],
    )
    second_events = list(
        runner.run(
            new_message=resume_message,
            user_id="hitl_user",
            session_id=session.id,
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        )
    )

    plan_output = None
    for event in reversed(second_events):
        if isinstance(event.output, dict) and "tasks" in event.output:
            plan_output = event.output
            break

    assert plan_output is not None
    dentist = next(
        task
        for task in plan_output["tasks"]
        if "dentist" in task["id"] or "dentist" in task["title"].lower()
    )
    assert dentist["due_date"] == "2026-08-15"

    stored = get_task_store().list_tasks(session.id, user_id="hitl_user")
    assert any(
        "dentist" in task.id and task.due_date and task.due_date.isoformat() == "2026-08-15"
        for task in stored
    )
