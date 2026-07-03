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

from datetime import date
from unittest.mock import MagicMock

from app.braindump_agent.models import Plan, PlanPhases, Task, TaskDependency, TaskStatus
from app.braindump_agent.task_store import (
    FirestoreTaskStore,
    InMemoryTaskStore,
    _doc_id,
    _doc_to_task,
    get_task_store,
    reset_task_store,
)


def _sample_plan() -> Plan:
    return Plan(
        phases=PlanPhases(today=["Call landlord"], this_week=["Renew passport"]),
        tasks=[
            Task(id="call_landlord", title="Call landlord", due_date=date(2026, 7, 2)),
            Task(id="renew_passport", title="Renew passport"),
        ],
    )


def test_save_plan_writes_tasks_and_deletes_orphans() -> None:
    client = MagicMock()
    collection = MagicMock()
    client.collection.return_value = collection

    stale_doc = MagicMock()
    stale_doc.get.return_value = "old_task"
    stale_doc.reference = MagicMock()
    collection.where.return_value.stream.return_value = [stale_doc]

    doc_ref = MagicMock()
    collection.document.return_value = doc_ref

    store = FirestoreTaskStore(client=client)
    result = store.save_plan("session-1", "user-1", _sample_plan())

    assert result == {"saved": 2, "session_id": "session-1"}
    client.batch.return_value.delete.assert_called_once_with(stale_doc.reference)
    assert client.batch.return_value.set.call_count == 3
    client.batch.return_value.commit.assert_called_once()


def test_save_plan_persists_dependencies_in_memory_store(monkeypatch) -> None:
    monkeypatch.setenv("BRAINDUMP_TASK_STORE", "memory")
    reset_task_store()
    store = get_task_store()
    assert isinstance(store, InMemoryTaskStore)

    plan = Plan(
        phases=PlanPhases(today=["Renew passport"], this_week=["Visit Dubai"]),
        tasks=[
            Task(id="renew_passport", title="Renew passport"),
            Task(id="visit_dubai", title="Visit Dubai"),
        ],
        dependencies=[
            TaskDependency.model_validate(
                {
                    "from": "renew_passport",
                    "to": "visit_dubai",
                    "reason": "Need a valid passport before international travel.",
                }
            )
        ],
    )

    store.save_plan("session-1", "user-1", plan)
    dependencies = store.get_dependencies("user-1")

    assert len(dependencies) == 1
    assert dependencies[0]["from"] == "renew_passport"
    assert dependencies[0]["to"] == "visit_dubai"


def test_list_due_today_filters_done_and_future_tasks() -> None:
    store = FirestoreTaskStore(client=MagicMock())
    store.list_tasks = MagicMock(  # type: ignore[method-assign]
        return_value=[
            Task(id="a", title="Overdue", due_date=date(2026, 7, 1)),
            Task(id="b", title="Today", due_date=date(2026, 7, 2)),
            Task(
                id="c",
                title="Done",
                due_date=date(2026, 7, 1),
                status=TaskStatus.DONE,
            ),
            Task(id="d", title="Later", due_date=date(2026, 7, 10)),
            Task(id="e", title="No date"),
        ]
    )

    due = store.list_due_today("session-1", today=date(2026, 7, 2))

    assert [task.id for task in due] == ["a", "b"]


def test_doc_id_is_session_scoped() -> None:
    assert _doc_id("sess", "renew_passport") == "sess__renew_passport"


def test_save_plan_replaces_tasks_when_agent_session_rotates(monkeypatch) -> None:
    """New agent session + same browser user should not leave stale tasks."""
    monkeypatch.setenv("BRAINDUMP_TASK_STORE", "memory")
    reset_task_store()
    store = get_task_store()
    assert isinstance(store, InMemoryTaskStore)

    first_plan = Plan(
        phases=PlanPhases(later=["Renew passport"]),
        tasks=[Task(id="renew_passport", title="Renew passport")],
    )
    second_plan = Plan(
        phases=PlanPhases(today=["Pay electricity bill"]),
        tasks=[Task(id="pay_bill", title="Pay electricity bill", due_date=date(2026, 7, 5))],
    )

    store.save_plan("agent-session-1", "browser-user", first_plan)
    store.save_plan("agent-session-2", "browser-user", second_plan)

    user_tasks = [
        _doc_to_task(data)
        for data in store._tasks.values()
        if data.get("user_id") == "browser-user"
    ]

    assert len(user_tasks) == 1
    assert user_tasks[0].id == "pay_bill"
    assert store.get_dependencies("browser-user") == []
