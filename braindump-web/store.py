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

from models import Task, TaskStatus

TASKS_COLLECTION = os.environ.get("BRAINDUMP_TASKS_COLLECTION", "tasks")
PLANS_COLLECTION = os.environ.get("BRAINDUMP_PLANS_COLLECTION", "plans")


def _doc_to_task(data: dict[str, Any]) -> Task:
    due_raw = data.get("due_date")
    due_date = date.fromisoformat(due_raw) if due_raw else None
    return Task(
        id=data["task_id"],
        title=data["title"],
        due_date=due_date,
        status=TaskStatus(data.get("status", TaskStatus.PENDING.value)),
        category=data.get("category"),
        phase=data.get("phase"),
        assumed_date=bool(data.get("assumed_date", False)),
    )


class TaskStore:
    """Firestore access for the web BFF (scoped by browser user id)."""

    def __init__(self, client: firestore.Client | None = None) -> None:
        self._client = client or firestore.Client(
            project=os.environ.get("GOOGLE_CLOUD_PROJECT")
        )

    def list_tasks_for_user(self, user_id: str) -> list[Task]:
        query = self._client.collection(TASKS_COLLECTION).where(
            "user_id", "==", user_id
        )
        tasks = [_doc_to_task(doc.to_dict()) for doc in query.stream()]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks

    def get_dependencies(self, user_id: str) -> list[dict[str, Any]]:
        snapshot = self._client.collection(PLANS_COLLECTION).document(user_id).get()
        if not snapshot.exists:
            return []
        data = snapshot.to_dict() or {}
        dependencies = data.get("dependencies") or []
        return dependencies if isinstance(dependencies, list) else []

    def _save_dependencies(self, user_id: str, dependencies: list[dict[str, Any]]) -> None:
        plan_ref = self._client.collection(PLANS_COLLECTION).document(user_id)
        snapshot = plan_ref.get()
        payload = {
            "dependencies": dependencies,
            "updated_at": datetime.now(timezone.utc),
        }
        if snapshot.exists:
            plan_ref.update(payload)
        elif dependencies:
            plan_ref.set({"user_id": user_id, **payload})

    @staticmethod
    def _dependency_involves_task(dependency: dict[str, Any], task_id: str) -> bool:
        return task_id in {
            dependency.get("from"),
            dependency.get("to"),
            dependency.get("from_task"),
            dependency.get("to_task"),
        }

    def delete_task(self, user_id: str, task_id: str) -> None:
        matches = (
            self._client.collection(TASKS_COLLECTION)
            .where("user_id", "==", user_id)
            .where("task_id", "==", task_id)
            .limit(1)
            .stream()
        )
        doc = next(matches, None)
        if doc is None:
            raise ValueError(f"Task not found: {task_id}")

        doc.reference.delete()
        filtered = [
            dep
            for dep in self.get_dependencies(user_id)
            if not self._dependency_involves_task(dep, task_id)
        ]
        self._save_dependencies(user_id, filtered)

    def clear_session(self, user_id: str) -> int:
        batch = self._client.batch()
        deleted_tasks = 0
        for doc in (
            self._client.collection(TASKS_COLLECTION)
            .where("user_id", "==", user_id)
            .stream()
        ):
            batch.delete(doc.reference)
            deleted_tasks += 1

        plan_ref = self._client.collection(PLANS_COLLECTION).document(user_id)
        if plan_ref.get().exists:
            batch.delete(plan_ref)

        batch.commit()
        return deleted_tasks

    def list_due_today(self, user_id: str, *, today: date | None = None) -> list[Task]:
        today = today or date.today()
        tasks = [
            task
            for task in self.list_tasks_for_user(user_id)
            if task.status != TaskStatus.DONE
            and task.due_date is not None
            and task.due_date <= today
        ]
        tasks.sort(key=lambda task: (task.due_date or date.max, task.title))
        return tasks

    def mark_done(self, user_id: str, task_id: str) -> Task:
        matches = (
            self._client.collection(TASKS_COLLECTION)
            .where("user_id", "==", user_id)
            .where("task_id", "==", task_id)
            .limit(1)
            .stream()
        )
        doc = next(matches, None)
        if doc is None:
            raise ValueError(f"Task not found: {task_id}")

        updates = {
            "status": TaskStatus.DONE.value,
            "updated_at": datetime.now(timezone.utc),
        }
        doc.reference.update(updates)
        merged = {**(doc.to_dict() or {}), **updates}
        return _doc_to_task(merged)


_store: TaskStore | None = None


def get_task_store() -> TaskStore:
    global _store
    if _store is None:
        _store = TaskStore()
    return _store
