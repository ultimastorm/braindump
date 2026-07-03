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

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import main
from agent_client import AgentRunResult
from config import AGENT_SESSION_COOKIE, SESSION_COOKIE
from models import Task, TaskStatus


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture
def mock_store():
    store = MagicMock()
    with patch.object(main, "get_task_store", return_value=store):
        yield store


def test_get_plan_returns_persisted_plan(client: TestClient, mock_store: MagicMock) -> None:
    tasks = [
        Task(id="renew_passport", title="Renew passport", phase="this_week"),
        Task(id="visit_dubai", title="Visit Dubai", phase="this_week"),
    ]
    dependencies = [{"from": "renew_passport", "to": "visit_dubai"}]
    mock_store.list_tasks_for_user.return_value = tasks
    mock_store.get_dependencies.return_value = dependencies

    response = client.get("/api/plan")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "complete"
    assert len(body["plan"]["tasks"]) == 2
    assert body["plan"]["dependencies"] == dependencies
    assert SESSION_COOKIE in response.cookies


def test_get_plan_404_when_no_saved_plan(client: TestClient, mock_store: MagicMock) -> None:
    mock_store.list_tasks_for_user.return_value = []

    response = client.get("/api/plan")

    assert response.status_code == 404


def test_delete_task_returns_updated_plan(client: TestClient, mock_store: MagicMock) -> None:
    remaining = [
        Task(id="visit_dubai", title="Visit Dubai", phase="this_week"),
    ]
    mock_store.get_dependencies.return_value = []
    mock_store.list_tasks_for_user.return_value = remaining

    response = client.delete("/api/tasks/renew_passport")

    assert response.status_code == 200
    body = response.json()
    assert body["deleted_task_id"] == "renew_passport"
    assert len(body["plan"]["tasks"]) == 1
    mock_store.delete_task.assert_called_once()


def test_clear_session_deletes_tasks_and_agent_cookie(
    client: TestClient,
    mock_store: MagicMock,
) -> None:
    mock_store.clear_session.return_value = 3
    client.cookies.set(AGENT_SESSION_COOKIE, "agent-session-1")

    response = client.delete("/api/session")

    assert response.status_code == 200
    assert response.json()["deleted_tasks"] == 3
    assert AGENT_SESSION_COOKIE not in response.cookies or not response.cookies.get(
        AGENT_SESSION_COOKIE
    )
    mock_store.clear_session.assert_called_once()


@patch("main.AGENT_RUNTIME_ID", "projects/p/locations/us-east1/reasoningEngines/123")
@patch("main.PROJECT_ID", "test-project")
@patch("main.run_brain_dump")
def test_create_plan_returns_complete(
    mock_run: MagicMock,
    client: TestClient,
) -> None:
    mock_run.return_value = AgentRunResult(
        status="complete",
        agent_session_id="agent-session-1",
        plan={
            "tasks": [{"id": "renew_passport", "title": "Renew passport"}],
            "phases": {"later": ["Renew passport"], "today": [], "this_week": []},
            "dependencies": [],
        },
        summary="# Your BrainDump plan",
    )

    response = client.post(
        "/api/plan",
        json={"brain_dump": "renew passport"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "complete"
    assert body["plan"]["tasks"]
    assert response.cookies.get(AGENT_SESSION_COOKIE) == "agent-session-1"


@patch("main.AGENT_RUNTIME_ID", "projects/p/locations/us-east1/reasoningEngines/123")
@patch("main.PROJECT_ID", "test-project")
@patch("main.run_brain_dump")
def test_create_plan_returns_error_for_empty_plan(
    mock_run: MagicMock,
    client: TestClient,
) -> None:
    mock_run.return_value = AgentRunResult(
        status="complete",
        agent_session_id="agent-session-1",
        plan={"tasks": [], "phases": {"today": [], "this_week": [], "later": []}},
        summary="I couldn't find any actionable tasks in that brain dump.",
    )

    response = client.post(
        "/api/plan",
        json={"brain_dump": "asdf qwerty"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert "actionable tasks" in body["message"].lower()


@patch("main.AGENT_RUNTIME_ID", "projects/p/locations/us-east1/reasoningEngines/123")
@patch("main.PROJECT_ID", "test-project")
def test_mark_task_done_returns_task(
    client: TestClient,
    mock_store: MagicMock,
) -> None:
    done_task = Task(
        id="renew_passport",
        title="Renew passport",
        status=TaskStatus.DONE,
        due_date=date(2026, 7, 2),
    )
    mock_store.mark_done.return_value = done_task

    response = client.post("/api/tasks/renew_passport/done")

    assert response.status_code == 200
    body = response.json()
    assert body["task"]["status"] == "done"
    mock_store.mark_done.assert_called_once()
