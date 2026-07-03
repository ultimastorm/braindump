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

from unittest.mock import MagicMock

from store import TaskStore


def _task_doc(task_id: str, user_id: str = "user-1") -> MagicMock:
    doc = MagicMock()
    doc.to_dict.return_value = {
        "task_id": task_id,
        "user_id": user_id,
        "title": task_id.replace("_", " ").title(),
        "status": "pending",
    }
    doc.reference = MagicMock()
    return doc


def test_delete_task_removes_matching_dependencies() -> None:
    client = MagicMock()
    tasks_collection = MagicMock()
    plans_collection = MagicMock()
    client.collection.side_effect = lambda name: (
        tasks_collection if name == "tasks" else plans_collection
    )

    task_doc = _task_doc("renew_passport")
    tasks_collection.where.return_value.where.return_value.limit.return_value.stream.return_value = iter(
        [task_doc]
    )

    plan_doc_ref = MagicMock()
    plans_collection.document.return_value = plan_doc_ref

    deps_snapshot = MagicMock()
    deps_snapshot.exists = True
    deps_snapshot.to_dict.return_value = {
        "dependencies": [
            {"from": "renew_passport", "to": "visit_dubai"},
            {"from": "book_hotel", "to": "visit_dubai"},
        ]
    }
    exists_snapshot = MagicMock()
    exists_snapshot.exists = True
    plan_doc_ref.get.side_effect = [deps_snapshot, exists_snapshot]

    store = TaskStore(client=client)
    store.delete_task("user-1", "renew_passport")

    task_doc.reference.delete.assert_called_once()
    plans_collection.document.return_value.update.assert_called_once()
    updated = plans_collection.document.return_value.update.call_args.args[0]
    assert updated["dependencies"] == [
        {"from": "book_hotel", "to": "visit_dubai"},
    ]


def test_clear_session_deletes_tasks_and_plan() -> None:
    client = MagicMock()
    tasks_collection = MagicMock()
    plans_collection = MagicMock()
    client.collection.side_effect = lambda name: (
        tasks_collection if name == "tasks" else plans_collection
    )

    task_docs = [_task_doc("a"), _task_doc("b")]
    tasks_collection.where.return_value.stream.return_value = iter(task_docs)

    plan_snapshot = MagicMock()
    plan_snapshot.exists = True
    plans_collection.document.return_value.get.return_value = plan_snapshot

    store = TaskStore(client=client)
    deleted = store.clear_session("user-1")

    assert deleted == 2
    client.batch.return_value.commit.assert_called_once()
