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

import logging
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from agent_client import AgentClientError, resume_agent_run, run_brain_dump
from config import (
    AGENT_RUNTIME_ID,
    AGENT_SESSION_COOKIE,
    APP_NAME,
    LOCATION,
    PROJECT_ID,
    SESSION_COOKIE,
)
from ics_export import tasks_to_ics
from models import TaskStatus
from plan_view import tasks_to_plan_view
from store import get_task_store

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("braindump_web")

app = FastAPI(title="BrainDump Web")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


class PlanRequest(BaseModel):
    brain_dump: str = Field(min_length=1)


class ClarificationInfo(BaseModel):
    interrupt_id: str
    message: str
    task_id: str | None = None
    task_title: str | None = None


class ResumePlanRequest(BaseModel):
    interrupt_id: str = Field(min_length=1)
    due_date: str | None = None
    skipped: bool = False


class PlanResponse(BaseModel):
    status: str
    message: str
    session_id: str
    plan: dict | None = None
    summary: str | None = None
    clarification: ClarificationInfo | None = None


class StoredPlanResponse(BaseModel):
    status: str
    plan: dict
    session_id: str


class DueTodayResponse(BaseModel):
    tasks: list[dict]
    session_id: str


class TaskDoneResponse(BaseModel):
    task: dict
    session_id: str


class TaskDeleteResponse(BaseModel):
    deleted_task_id: str
    plan: dict
    session_id: str


class SessionClearResponse(BaseModel):
    deleted_tasks: int
    session_id: str


def _get_or_create_session_id(request: Request, response: Response | None = None) -> str:
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        session_id = str(uuid.uuid4())
        if response is not None:
            response.set_cookie(
                SESSION_COOKIE,
                session_id,
                httponly=True,
                samesite="lax",
                max_age=60 * 60 * 24 * 30,
            )
    return session_id


def _plan_has_tasks(plan: dict | None) -> bool:
    return bool(plan and plan.get("tasks"))


def _empty_plan_message(summary: str | None) -> str:
    if summary and "couldn't" in summary.lower():
        return summary
    return (
        "I couldn't find any actionable tasks in that brain dump. "
        "Try listing errands, deadlines, or appointments."
    )


def _user_input_error_message(detail: str) -> str | None:
    lowered = detail.lower()
    if "prompt injection" in lowered:
        if detail.startswith("I couldn't build a valid plan: "):
            return detail[len("I couldn't build a valid plan: ") :]
        return detail
    if "couldn't find any actionable tasks" in lowered:
        prefix = "I couldn't build a valid plan: "
        if detail.startswith(prefix):
            return detail[len(prefix) :]
        return detail
    if detail.startswith("I couldn't build a valid plan:"):
        return detail[len("I couldn't build a valid plan:") :].strip()
    return None


def _set_agent_session_cookie(response: Response, agent_session_id: str | None) -> None:
    if not agent_session_id:
        return
    response.set_cookie(
        AGENT_SESSION_COOKIE,
        agent_session_id,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )


@app.get("/", response_class=HTMLResponse)
async def home(request: Request) -> Response:
    response = templates.TemplateResponse(
        request=request,
        name="index.html",
        context={},
    )
    _get_or_create_session_id(request, response)
    return response


@app.get("/api/config")
async def get_config(request: Request, response: Response) -> dict[str, str | bool]:
    session_id = _get_or_create_session_id(request, response)
    return {
        "project_id": PROJECT_ID,
        "agent_runtime_id": AGENT_RUNTIME_ID,
        "location": LOCATION,
        "app_name": APP_NAME,
        "session_id": session_id,
        "agent_configured": bool(PROJECT_ID and AGENT_RUNTIME_ID),
    }


@app.post("/api/plan", response_model=PlanResponse)
async def create_plan(
    request: Request, response: Response, body: PlanRequest
) -> PlanResponse:
    session_id = _get_or_create_session_id(request, response)
    if not PROJECT_ID or not AGENT_RUNTIME_ID:
        raise HTTPException(
            status_code=503,
            detail="Agent Runtime is not configured on this server.",
        )

    agent_session_id = request.cookies.get(AGENT_SESSION_COOKIE)
    try:
        result = run_brain_dump(
            user_id=session_id,
            brain_dump=body.brain_dump,
            agent_session_id=agent_session_id,
        )
    except AgentClientError as exc:
        if message := _user_input_error_message(str(exc)):
            return PlanResponse(
                status="error",
                message=message,
                session_id=session_id,
            )
        logger.exception("Agent plan request failed for session %s", session_id)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected plan request failure for session %s", session_id)
        raise HTTPException(
            status_code=502,
            detail="Plan request failed. Please try again.",
        ) from exc

    _set_agent_session_cookie(response, result.agent_session_id)
    if result.status == "needs_input" and result.clarification:
        return PlanResponse(
            status="needs_input",
            message="Please confirm an ambiguous date before saving your plan.",
            clarification=ClarificationInfo(
                interrupt_id=result.clarification.interrupt_id,
                message=result.clarification.message,
                task_id=result.clarification.task_id,
                task_title=result.clarification.task_title,
            ),
            session_id=session_id,
        )

    if not _plan_has_tasks(result.plan):
        return PlanResponse(
            status="error",
            message=_empty_plan_message(result.summary),
            session_id=session_id,
        )

    return PlanResponse(
        status="complete",
        message="Plan created.",
        plan=result.plan or {},
        summary=result.summary,
        session_id=session_id,
    )


@app.get("/api/plan", response_model=StoredPlanResponse)
async def get_plan(request: Request, response: Response) -> StoredPlanResponse:
    """Return the persisted plan for the current browser session."""
    session_id = _get_or_create_session_id(request, response)
    store = get_task_store()
    tasks = store.list_tasks_for_user(session_id)
    if not tasks:
        raise HTTPException(status_code=404, detail="No saved plan for this session.")

    return StoredPlanResponse(
        status="complete",
        plan=tasks_to_plan_view(tasks, store.get_dependencies(session_id)),
        session_id=session_id,
    )


@app.post("/api/plan/resume", response_model=PlanResponse)
async def resume_plan(
    request: Request, response: Response, body: ResumePlanRequest
) -> PlanResponse:
    session_id = _get_or_create_session_id(request, response)
    agent_session_id = request.cookies.get(AGENT_SESSION_COOKIE)
    if not agent_session_id:
        raise HTTPException(
            status_code=400,
            detail="No in-progress agent session. Submit a brain dump first.",
        )

    resume_payload: dict[str, str | bool]
    if body.skipped:
        resume_payload = {"skipped": True}
    elif body.due_date:
        resume_payload = {"due_date": body.due_date}
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide due_date or set skipped=true.",
        )

    try:
        result = resume_agent_run(
            user_id=session_id,
            agent_session_id=agent_session_id,
            interrupt_id=body.interrupt_id,
            response=resume_payload,
        )
    except AgentClientError as exc:
        if message := _user_input_error_message(str(exc)):
            return PlanResponse(
                status="error",
                message=message,
                session_id=session_id,
            )
        logger.exception("Agent resume failed for session %s", session_id)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected resume failure for session %s", session_id)
        raise HTTPException(
            status_code=502,
            detail="Could not resume plan. Please try again.",
        ) from exc

    _set_agent_session_cookie(response, result.agent_session_id)
    if result.status == "needs_input" and result.clarification:
        return PlanResponse(
            status="needs_input",
            message="One more date needs confirmation.",
            clarification=ClarificationInfo(
                interrupt_id=result.clarification.interrupt_id,
                message=result.clarification.message,
                task_id=result.clarification.task_id,
                task_title=result.clarification.task_title,
            ),
            session_id=session_id,
        )

    if not _plan_has_tasks(result.plan):
        return PlanResponse(
            status="error",
            message=_empty_plan_message(result.summary),
            session_id=session_id,
        )

    return PlanResponse(
        status="complete",
        message="Plan created.",
        plan=result.plan or {},
        summary=result.summary,
        session_id=session_id,
    )


@app.get("/api/due-today", response_model=DueTodayResponse)
async def due_today(request: Request, response: Response) -> DueTodayResponse:
    session_id = _get_or_create_session_id(request, response)
    tasks = get_task_store().list_due_today(session_id)
    return DueTodayResponse(
        tasks=[task.model_dump(mode="json") for task in tasks],
        session_id=session_id,
    )


@app.post("/api/tasks/{task_id}/done", response_model=TaskDoneResponse)
async def mark_task_done(
    task_id: str,
    request: Request,
    response: Response,
) -> TaskDoneResponse:
    session_id = _get_or_create_session_id(request, response)
    try:
        task = get_task_store().mark_done(session_id, task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return TaskDoneResponse(
        task=task.model_dump(mode="json"),
        session_id=session_id,
    )


@app.delete("/api/tasks/{task_id}", response_model=TaskDeleteResponse)
async def delete_task(
    task_id: str,
    request: Request,
    response: Response,
) -> TaskDeleteResponse:
    session_id = _get_or_create_session_id(request, response)
    store = get_task_store()
    try:
        store.delete_task(session_id, task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    tasks = store.list_tasks_for_user(session_id)
    plan = tasks_to_plan_view(tasks, store.get_dependencies(session_id))
    return TaskDeleteResponse(
        deleted_task_id=task_id,
        plan=plan,
        session_id=session_id,
    )


@app.delete("/api/session", response_model=SessionClearResponse)
async def clear_session(request: Request, response: Response) -> SessionClearResponse:
    """Delete all tasks, dependencies, and agent session state for this browser session."""
    session_id = _get_or_create_session_id(request, response)
    deleted_tasks = get_task_store().clear_session(session_id)
    response.delete_cookie(AGENT_SESSION_COOKIE)
    return SessionClearResponse(
        deleted_tasks=deleted_tasks,
        session_id=session_id,
    )


@app.get("/api/export.ics")
async def export_ics(request: Request, response: Response) -> Response:
    """Download pending tasks with due dates as an iCalendar file."""
    session_id = _get_or_create_session_id(request, response)
    tasks = [
        task
        for task in get_task_store().list_tasks_for_user(session_id)
        if task.due_date is not None and task.status != TaskStatus.DONE
    ]
    if not tasks:
        raise HTTPException(
            status_code=404,
            detail="No dated pending tasks to export.",
        )

    ics_body = tasks_to_ics(tasks)
    return Response(
        content=ics_body,
        media_type="text/calendar",
        headers={
            "Content-Disposition": 'attachment; filename="braindump.ics"',
        },
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8080"))
    uvicorn.run(app, host="0.0.0.0", port=port)
