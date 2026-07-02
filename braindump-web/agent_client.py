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

import json
import logging
from typing import Any

import vertexai
from vertexai._genai import types

from config import AGENT_RUNTIME_ID, LOCATION, PROJECT_ID, reasoning_engine_id

logger = logging.getLogger("braindump_web.agent_client")


class AgentClientError(RuntimeError):
    pass


def _looks_like_plan(value: Any) -> bool:
    return isinstance(value, dict) and "tasks" in value and "phases" in value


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


def run_brain_dump(
    *,
    user_id: str,
    brain_dump: str,
    agent_session_id: str | None = None,
) -> tuple[dict[str, Any], str | None, str]:
    """Call deployed Agent Runtime server-side and return plan, session id, summary."""
    if not PROJECT_ID or not AGENT_RUNTIME_ID:
        raise AgentClientError("GOOGLE_CLOUD_PROJECT and AGENT_RUNTIME_ID must be set.")

    engine_id = reasoning_engine_id()
    vertexai.init(project=PROJECT_ID, location=LOCATION)
    client = vertexai.Client(project=PROJECT_ID, location=LOCATION)

    query_config = types.QueryAgentEngineConfig(
        class_method="async_stream_query",
        input={
            "user_id": user_id,
            "session_id": agent_session_id,
            "message": {
                "role": "user",
                "parts": [{"text": brain_dump}],
            },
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
    resolved_session_id = agent_session_id
    error_text: str | None = None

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

        if text := _extract_text_from_payload(payload):
            summary = text
            if "I couldn't build a valid plan" in text:
                error_text = text

    if error_text:
        raise AgentClientError(error_text)

    if plan is None:
        raise AgentClientError("Agent did not return a structured plan.")

    return plan, resolved_session_id, summary or "Plan created."
