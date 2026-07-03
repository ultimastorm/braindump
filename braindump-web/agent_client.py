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

import asyncio
import json
import logging
from concurrent import futures
from dataclasses import dataclass
from typing import Any, Literal

import vertexai
from google.adk.sessions.vertex_ai_session_service import VertexAiSessionService
from google.genai.errors import ClientError
from vertexai._genai import types

from config import AGENT_RUNTIME_ID, APP_NAME, LOCATION, PROJECT_ID, reasoning_engine_id

logger = logging.getLogger("braindump_web.agent_client")

REQUEST_INPUT_FUNCTION = "adk_request_input"
_session_service: VertexAiSessionService | None = None


class AgentClientError(RuntimeError):
    pass


def _get_session_service() -> VertexAiSessionService:
    global _session_service
    if _session_service is None:
        _session_service = VertexAiSessionService(
            project=PROJECT_ID,
            location=LOCATION,
            agent_engine_id=reasoning_engine_id(),
        )
    return _session_service


async def _ensure_agent_session(
    user_id: str,
    agent_session_id: str | None,
) -> str:
    if agent_session_id:
        return agent_session_id
    session = await _get_session_service().create_session(
        app_name=APP_NAME,
        user_id=user_id,
    )
    return session.id


def _ensure_agent_session_sync(
    user_id: str,
    agent_session_id: str | None,
) -> str:
    coro = _ensure_agent_session(user_id, agent_session_id)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with futures.ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


@dataclass
class ClarificationRequest:
    interrupt_id: str
    message: str
    task_id: str | None = None
    task_title: str | None = None


@dataclass
class AgentRunResult:
    status: Literal["complete", "needs_input"]
    agent_session_id: str | None
    plan: dict[str, Any] | None = None
    summary: str | None = None
    clarification: ClarificationRequest | None = None


def _looks_like_plan(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and "tasks" in value
        and "phases" in value
        and len(value.get("tasks") or []) > 0
    )


def _extract_plan_from_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    if _looks_like_plan(payload.get("output")):
        return payload["output"]

    actions = payload.get("actions") or {}
    state_delta = actions.get("state_delta") or {}
    if _looks_like_plan(state_delta.get("plan")):
        return state_delta["plan"]

    if _looks_like_plan(payload.get("state", {}).get("plan")):
        return payload["state"]["plan"]

    return None


def _extract_text_from_payload(payload: dict[str, Any]) -> str | None:
    content = payload.get("content") or {}
    parts = content.get("parts") or []
    texts = [part.get("text") for part in parts if part.get("text")]
    return texts[-1] if texts else None


def _extract_clarification(payload: dict[str, Any]) -> ClarificationRequest | None:
    content = payload.get("content") or {}
    for part in content.get("parts") or []:
        function_call = part.get("function_call") or part.get("functionCall")
        if not function_call:
            continue
        if function_call.get("name") != REQUEST_INPUT_FUNCTION:
            continue
        args = function_call.get("args") or {}
        payload_data = args.get("payload") or {}
        if isinstance(payload_data, str):
            try:
                payload_data = json.loads(payload_data)
            except json.JSONDecodeError:
                payload_data = {}
        return ClarificationRequest(
            interrupt_id=function_call.get("id") or args.get("interruptId") or "",
            message=args.get("message") or "Please provide more information.",
            task_id=payload_data.get("task_id"),
            task_title=payload_data.get("task_title"),
        )
    return None


def _build_user_message(text: str | None = None) -> dict[str, Any]:
    if not text:
        raise AgentClientError("Brain dump text is required for a new plan request.")
    return {
        "role": "user",
        "parts": [{"text": text}],
    }


def _build_resume_message(
    interrupt_id: str,
    response: dict[str, Any],
) -> dict[str, Any]:
    return {
        "role": "user",
        "parts": [
            {
                "functionResponse": {
                    "id": interrupt_id,
                    "name": REQUEST_INPUT_FUNCTION,
                    "response": response,
                }
            }
        ],
    }


def _stream_agent(
    *,
    user_id: str,
    agent_session_id: str | None,
    message: dict[str, Any],
) -> AgentRunResult:
    if not PROJECT_ID or not AGENT_RUNTIME_ID:
        raise AgentClientError("GOOGLE_CLOUD_PROJECT and AGENT_RUNTIME_ID must be set.")

    resolved_session_id = _ensure_agent_session_sync(user_id, agent_session_id)
    engine_id = reasoning_engine_id()
    vertexai.init(project=PROJECT_ID, location=LOCATION)
    client = vertexai.Client(project=PROJECT_ID, location=LOCATION)

    query_config = types.QueryAgentEngineConfig(
        class_method="async_stream_query",
        input={
            "user_id": user_id,
            "session_id": resolved_session_id,
            "message": message,
        },
    )

    stream = client.agent_engines._stream_query(
        name=(
            f"projects/{PROJECT_ID}/locations/{LOCATION}/reasoningEngines/{engine_id}"
        ),
        config=query_config,
    )

    plan: dict[str, Any] | None = None
    summary: str | None = None
    clarification: ClarificationRequest | None = None
    error_text: str | None = None

    try:
        for chunk in stream:
            if not chunk.body:
                continue
            try:
                payload = json.loads(chunk.body)
            except json.JSONDecodeError:
                continue

            if payload.get("session_id"):
                resolved_session_id = payload["session_id"]

            if found := _extract_plan_from_payload(payload):
                plan = found

            if found_clarification := _extract_clarification(payload):
                clarification = found_clarification

            if text := _extract_text_from_payload(payload):
                summary = text
            if text and (
                "I couldn't build a valid plan" in text
                or "couldn't find any actionable tasks" in text
                or "prompt injection" in text.lower()
            ):
                error_text = text
    except ClientError as exc:
        raise AgentClientError(
            "Agent Runtime is unavailable. Please try again in a moment."
        ) from exc

    if error_text:
        raise AgentClientError(error_text)

    if clarification:
        return AgentRunResult(
            status="needs_input",
            agent_session_id=resolved_session_id,
            clarification=clarification,
            summary=summary,
        )

    if plan is None:
        raise AgentClientError("Agent did not return a structured plan.")

    return AgentRunResult(
        status="complete",
        agent_session_id=resolved_session_id,
        plan=plan,
        summary=summary or "Plan created.",
    )


def run_brain_dump(
    *,
    user_id: str,
    brain_dump: str,
    agent_session_id: str | None = None,
) -> AgentRunResult:
    """Call deployed Agent Runtime and return a completed plan or clarification request."""
    return _stream_agent(
        user_id=user_id,
        agent_session_id=agent_session_id,
        message=_build_user_message(brain_dump),
    )


def resume_agent_run(
    *,
    user_id: str,
    agent_session_id: str,
    interrupt_id: str,
    response: dict[str, Any],
) -> AgentRunResult:
    """Resume a paused agent run with HITL input."""
    return _stream_agent(
        user_id=user_id,
        agent_session_id=agent_session_id,
        message=_build_resume_message(interrupt_id, response),
    )
