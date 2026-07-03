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

import os
from datetime import date, datetime, timezone
from typing import Any

from google.cloud import firestore

from app.braindump_agent.models import Plan, Task, TaskDependency, TaskStatus

TASKS_COLLECTION = os.environ.get("BRAINDUMP_TASKS_COLLECTION", "tasks")
PLANS_COLLECTION = os.environ.get("BRAINDUMP_PLANS_COLLECTION", "plans")


def _doc_id(session_id: str, task_id: str) -> str:
    return f"{session_id}__{task_id}"


def _infer_phase(task: Task, plan: Plan) -> str | None:
    if task.phase:
        return task.phase
    for phase_name in ("today", "this_week", "later"):
        if task.title in getattr(plan.phases, phase_name):
            return phase_name
    return None


def _task_to_doc(
    session_id: str,
    user_id: str,
    task: Task,
    phase: str | None,
) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "user_id": user_id,
        "task_id": task.id,
        "title": task.title,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "status": task.status.value,
        "category": task.category,
        "phase": phase,
        "assumed_date": task.assumed_date,
        "updated_at": datetime.now(timezone.utc),
    }


def _dependencies_to_docs(dependencies: list[TaskDependency]) -> list[dict[str, Any]]:
    return [dep.model_dump(mode="json", by_alias=True) for dep in dependencies]


def _dependency_key(dep: dict[str, Any]) -> tuple[str, str]:
    return (
        dep.get("from") or dep.get("from_task") or "",
        dep.get("to") or dep.get("to_task") or "",
    )


def _merge_dependencies(
    existing: list[dict[str, Any]], new: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for dep in existing + new:
        key = _dependency_key(dep)
        if key[0] and key[1]:
            merged[key] = dep
    return list(merged.values())


def _doc_to_task(data: dict[str, Any]) -> Task:
    due_raw = data.get("due_date")
    due_date = date.fromisoformat(due_raw) if due_raw else None
    status_raw = data.get("status", TaskStatus.PENDING.value)
    return Task(
        id=data["task_id"],
        title=data["title"],
        due_date=due_date,
        status=TaskStatus(status_raw),
        category=data.get("category"),
        phase=data.get("phase"),
        assumed_date=bool(data.get("assumed_date", False)),
    )


class FirestoreTaskStore:
    """Firestore-backed task persistence shared by the agent and web BFF."""

    def __init__(self, client: firestore.Client | None = None) -> None:
        self._client = client or firestore.Client(
            project=os.environ.get("GOOGLE_CLOUD_PROJECT")
        )

    def save_plan(self, session_id: str, user_id: str, plan: Plan) -> dict[str, Any]:
        """Merge new plan tasks into the user's existing tasks."""
        batch = self._client.batch()
        new_task_ids = {task.id for task in plan.tasks}

        for doc in (
            self._client.collection(TASKS_COLLECTION)
            .where("user_id", "==", user_id)
            .stream()
        ):
            if doc.get("task_id") in new_task_ids:
                batch.delete(doc.reference)

        for task in plan.tasks:
            phase = _infer_phase(task, plan)
            doc_ref = self._client.collection(TASKS_COLLECTION).document(
                _doc_id(session_id, task.id)
            )
            batch.set(
                doc_ref,
                _task_to_doc(session_id, user_id, task, phase),
            )

        plan_ref = self._client.collection(PLANS_COLLECTION).document(user_id)
        batch.set(
            plan_ref,
            {
                "user_id": user_id,
                "session_id": session_id,
                "dependencies": _merge_dependencies(
                    self.get_dependencies(user_id),
                    _dependencies_to_docs(plan.dependencies),
                ),
                "updated_at": datetime.now(timezone.utc),
            },
        )

        batch.commit()
        return {"saved": len(plan.tasks), "session_id": session_id}

    def get_dependencies(self, user_id: str) -> list[dict[str, Any]]:
        """Return persisted dependency edges for a user's latest plan."""
        snapshot = self._client.collection(PLANS_COLLECTION).document(user_id).get()
        if not snapshot.exists:
            return []
        data = snapshot.to_dict() or {}
        dependencies = data.get("dependencies") or []
        return dependencies if isinstance(dependencies, list) else []

    def list_tasks(self, session_id: str, user_id: str | None = None) -> list[Task]:
        """List all tasks for a session."""
        query = self._client.collection(TASKS_COLLECTION).where(
            "session_id", "==", session_id
        )
        if user_id is not None:
            query = query.where("user_id", "==", user_id)

        tasks = [_doc_to_task(doc.to_dict()) for doc in query.stream()]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks

    def update_task(
        self,
        session_id: str,
        task_id: str,
        *,
        status: TaskStatus | None = None,
        user_id: str | None = None,
    ) -> Task:
        """Update a single task (e.g. mark done)."""
        doc_ref = self._client.collection(TASKS_COLLECTION).document(
            _doc_id(session_id, task_id)
        )
        snapshot = doc_ref.get()
        if not snapshot.exists:
            raise ValueError(f"Task not found: {task_id}")

        data = snapshot.to_dict() or {}
        if user_id is not None and data.get("user_id") != user_id:
            raise ValueError(f"Task not found: {task_id}")

        updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
        if status is not None:
            updates["status"] = status.value

        doc_ref.update(updates)
        merged = {**data, **updates}
        return _doc_to_task(merged)

    def list_due_today(
        self,
        session_id: str,
        user_id: str | None = None,
        *,
        today: date | None = None,
    ) -> list[Task]:
        """Return pending/overdue tasks due on or before today."""
        today = today or date.today()
        tasks = [
            task
            for task in self.list_tasks(session_id, user_id=user_id)
            if task.status != TaskStatus.DONE
            and task.due_date is not None
            and task.due_date <= today
        ]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks


class InMemoryTaskStore:
    """Process-local task store for tests and local dev without Firestore."""

    def __init__(self) -> None:
        self._tasks: dict[str, dict[str, Any]] = {}
        self._plan_metadata: dict[str, dict[str, Any]] = {}

    def save_plan(self, session_id: str, user_id: str, plan: Plan) -> dict[str, Any]:
        new_task_ids = {task.id for task in plan.tasks}
        self._tasks = {
            key: value
            for key, value in self._tasks.items()
            if not (
                value.get("user_id") == user_id
                and value.get("task_id") in new_task_ids
            )
        }
        for task in plan.tasks:
            phase = _infer_phase(task, plan)
            key = _doc_id(session_id, task.id)
            self._tasks[key] = _task_to_doc(session_id, user_id, task, phase)
        self._plan_metadata[user_id] = {
            "user_id": user_id,
            "session_id": session_id,
            "dependencies": _merge_dependencies(
                self.get_dependencies(user_id),
                _dependencies_to_docs(plan.dependencies),
            ),
            "updated_at": datetime.now(timezone.utc),
        }
        return {"saved": len(plan.tasks), "session_id": session_id}

    def get_dependencies(self, user_id: str) -> list[dict[str, Any]]:
        metadata = self._plan_metadata.get(user_id) or {}
        dependencies = metadata.get("dependencies") or []
        return dependencies if isinstance(dependencies, list) else []

    def list_tasks(self, session_id: str, user_id: str | None = None) -> list[Task]:
        tasks = [
            _doc_to_task(data)
            for key, data in self._tasks.items()
            if data["session_id"] == session_id
            and (user_id is None or data.get("user_id") == user_id)
        ]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks

    def update_task(
        self,
        session_id: str,
        task_id: str,
        *,
        status: TaskStatus | None = None,
        user_id: str | None = None,
    ) -> Task:
        key = _doc_id(session_id, task_id)
        data = self._tasks.get(key)
        if data is None:
            raise ValueError(f"Task not found: {task_id}")
        if user_id is not None and data.get("user_id") != user_id:
            raise ValueError(f"Task not found: {task_id}")

        updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
        if status is not None:
            updates["status"] = status.value
        merged = {**data, **updates}
        self._tasks[key] = merged
        return _doc_to_task(merged)

    def list_due_today(
        self,
        session_id: str,
        user_id: str | None = None,
        *,
        today: date | None = None,
    ) -> list[Task]:
        today = today or date.today()
        tasks = [
            task
            for task in self.list_tasks(session_id, user_id=user_id)
            if task.status != TaskStatus.DONE
            and task.due_date is not None
            and task.due_date <= today
        ]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks


_store: FirestoreTaskStore | InMemoryTaskStore | None = None


def reset_task_store() -> None:
    global _store
    _store = None


def get_task_store() -> FirestoreTaskStore | InMemoryTaskStore:
    global _store
    if _store is None:
        backend = os.environ.get("BRAINDUMP_TASK_STORE", "firestore").lower()
        if backend == "memory":
            _store = InMemoryTaskStore()
        else:
            _store = FirestoreTaskStore()
    return _store
