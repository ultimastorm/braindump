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

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from config import AGENT_RUNTIME_ID, APP_NAME, LOCATION, PROJECT_ID, SESSION_COOKIE

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("braindump_web")

app = FastAPI(title="BrainDump Web")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


class PlanRequest(BaseModel):
    brain_dump: str = Field(min_length=1)


class PlanResponse(BaseModel):
    message: str
    plan: dict | None = None
    session_id: str


class DueTodayResponse(BaseModel):
    tasks: list[dict]
    session_id: str


class TaskDoneResponse(BaseModel):
    task: dict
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
async def get_config(request: Request, response: Response) -> dict[str, str]:
    session_id = _get_or_create_session_id(request, response)
    return {
        "project_id": PROJECT_ID,
        "agent_runtime_id": AGENT_RUNTIME_ID,
        "location": LOCATION,
        "app_name": APP_NAME,
        "session_id": session_id,
    }


@app.post("/api/plan", response_model=PlanResponse)
async def create_plan(request: Request, response: Response, body: PlanRequest) -> PlanResponse:
    """Stub: Step 10 will call Agent Runtime server-side and return the structured plan."""
    session_id = _get_or_create_session_id(request, response)
    logger.info("Plan request received for session %s", session_id)
    return PlanResponse(
        message="Skeleton only — agent integration arrives in the next step.",
        plan={
            "phases": {"today": [], "this_week": [], "later": []},
            "dependencies": [],
            "tasks": [],
            "input_preview": body.brain_dump[:120],
        },
        session_id=session_id,
    )


@app.get("/api/due-today", response_model=DueTodayResponse)
async def due_today(request: Request, response: Response) -> DueTodayResponse:
    """Stub: Step 10 will read tasks from Firestore."""
    session_id = _get_or_create_session_id(request, response)
    return DueTodayResponse(tasks=[], session_id=session_id)


@app.post("/api/tasks/{task_id}/done", response_model=TaskDoneResponse)
async def mark_task_done(
    task_id: str,
    request: Request,
    response: Response,
) -> TaskDoneResponse:
    """Stub: Step 10 will update Firestore task status."""
    session_id = _get_or_create_session_id(request, response)
    return TaskDoneResponse(
        task={"id": task_id, "status": "done", "stub": True},
        session_id=session_id,
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8080"))
    uvicorn.run(app, host="0.0.0.0", port=port)
