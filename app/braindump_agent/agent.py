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

import json
import os
from collections.abc import Generator
from datetime import date
from typing import Any

from google import genai
from google.adk.agents.context import Context
from google.adk.apps import App, ResumabilityConfig
from google.adk.events.event import Event
from google.adk.workflow import Workflow
from google.genai import types

from app.braindump_agent.config import MODEL_NAME, VERTEX_LOCATION
from app.braindump_agent.hitl import clarify_ambiguous_dates
from app.braindump_agent.mcp_client import save_plan_via_mcp
from app.braindump_agent.models import Plan
from app.braindump_agent.security import _CLEAN, _SECURITY_ALERT, security_checkpoint
from app.braindump_agent.validators import validate_plan

_OK = "ok"
_ERROR = "error"
_SECURITY_ALERT = "security_alert"


def _extract_text(node_input: Any) -> str:
    if hasattr(node_input, "parts") and node_input.parts:
        return node_input.parts[0].text or ""
    if isinstance(node_input, str):
        return node_input
    return str(node_input)


def _genai_client() -> genai.Client:
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "True").lower() == "true"
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if use_vertex:
        return genai.Client(
            vertexai=True, project=project, location=VERTEX_LOCATION
        )
    return genai.Client()


def _format_plan_summary(plan: Plan) -> str:
    lines = ["# Your BrainDump plan", ""]

    for label, key in (
        ("Today", "today"),
        ("This week", "this_week"),
        ("Later", "later"),
    ):
        titles = getattr(plan.phases, key)
        if titles:
            lines.append(f"## {label}")
            lines.extend(f"- {title}" for title in titles)
            lines.append("")

    if plan.dependencies:
        lines.append("## Dependencies")
        for dep in plan.dependencies:
            reason = f" ({dep.reason})" if dep.reason else ""
            lines.append(f"- {dep.from_task} → {dep.to_task}{reason}")
        lines.append("")

    if plan.tasks:
        lines.append("## Tasks")
        for task in plan.tasks:
            due = task.due_date.isoformat() if task.due_date else "TBD"
            assumed = " [assumed date]" if task.assumed_date else ""
            lines.append(f"- **{task.title}** — due {due}{assumed}")
        lines.append("")

    lines.append("---")
    lines.append("_Structured plan saved to Firestore and session state._")
    return "\n".join(lines)


def parse_brain_dump(node_input: Any) -> Event:
    """Extract raw brain-dump text from the user message."""
    try:
        text = _extract_text(node_input).strip()
        if not text:
            raise ValueError("Please paste a brain dump with at least one task or errand.")
        return Event(output=text, route=_OK)
    except ValueError as exc:
        return Event(output=str(exc), route=_ERROR)


def generate_plan(node_input: str) -> Event:
    """Use Gemini to extract tasks, dependencies, and phased schedule."""
    try:
        today = date.today().isoformat()
        prompt = f"""
You are BrainDump, a life-admin planning assistant.

Today's date: {today}

The user pasted an unstructured brain dump. Extract actionable tasks, infer a dependency graph
(prerequisite → dependent), assign due dates when explicit or reasonably inferable, and group
task titles into phases:
- today: urgent or explicitly due today
- this_week: within the next 7 days or vague near-term items
- later: everything else

Rules:
- Use stable snake_case task ids (e.g. renew_passport, book_flights).
- Each dependency "from" must be completed before "to".
- Never invent legal/medical deadlines; if unsure, set needs_clarification=true and leave due_date null.
- Include every extracted task in the tasks array with matching id and title.
- If the input is gibberish, random characters, or has no real life-admin tasks, return an
  empty tasks array and empty phases (do not invent placeholder tasks).
- For ambiguous items (e.g. "dentist sometime", "maybe call mom"), set needs_clarification=true,
  leave due_date null, and do not set assumed_date.
- Only set due_date when the user gave an explicit or clearly inferable deadline.

Brain dump:
{node_input}
"""

        client = _genai_client()
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Plan,
            ),
        )
        return Event(output=json.loads(response.text), route=_OK)
    except Exception as exc:
        return Event(output=str(exc), route=_ERROR)


def validate_plan_node(node_input: dict[str, Any]) -> Event:
    """Validate dependency graph and task references."""
    try:
        plan = Plan.model_validate(node_input)
        validate_plan(plan)
        return Event(output=plan, route=_OK)
    except Exception as exc:
        return Event(output=str(exc), route=_ERROR)


def persist_plan(ctx: Context, node_input: Plan) -> Event:
    """Persist validated tasks via MCP task server (with direct-store fallback)."""
    try:
        save_plan_via_mcp(
            session_id=ctx.session.id,
            user_id=ctx.session.user_id,
            plan=node_input,
        )
        return Event(output=node_input, route=_OK)
    except Exception as exc:
        return Event(output=str(exc), route=_ERROR)


def format_response(node_input: Plan) -> Generator[Event, None, None]:
    """Return a readable summary plus structured plan in session state."""
    summary = _format_plan_summary(node_input)
    plan_json = node_input.model_dump(mode="json")
    yield Event(
        content=types.Content(
            role="model", parts=[types.Part.from_text(text=summary)]
        ),
        output=plan_json,
        state={"plan": plan_json},
    )


def format_error(node_input: str) -> Generator[Event, None, None]:
    """Surface planning errors to the user."""
    message = f"I couldn't build a valid plan: {node_input}"
    yield Event(
        content=types.Content(
            role="model", parts=[types.Part.from_text(text=message)]
        ),
        output={"error": node_input},
    )


root_agent = Workflow(
    name="braindump_planner",
    edges=[
        ("START", parse_brain_dump),
        (parse_brain_dump, {_OK: security_checkpoint, _ERROR: format_error}),
        (security_checkpoint, {_CLEAN: generate_plan, _SECURITY_ALERT: format_error}),
        (generate_plan, {_OK: validate_plan_node, _ERROR: format_error}),
        (validate_plan_node, {_OK: clarify_ambiguous_dates, _ERROR: format_error}),
        (clarify_ambiguous_dates, {_OK: persist_plan, _ERROR: format_error}),
        (persist_plan, {_OK: format_response, _ERROR: format_error}),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(is_resumable=True),
)
