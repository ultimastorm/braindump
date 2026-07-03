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

from app.braindump_agent.models import Plan, TaskDependency


class DependencyCycleError(ValueError):
    """Raised when the dependency graph contains a cycle."""


def find_cycle_path(edges: list[tuple[str, str]]) -> list[str] | None:
    """Return a cycle path if one exists, else None.

    edges are (prerequisite, dependent) pairs: prerequisite must finish before dependent.
    """
    graph: dict[str, list[str]] = {}
    nodes: set[str] = set()
    for prereq, dependent in edges:
        graph.setdefault(prereq, []).append(dependent)
        nodes.add(prereq)
        nodes.add(dependent)

    visited: set[str] = set()
    stack: set[str] = set()
    path: list[str] = []

    def dfs(node: str) -> list[str] | None:
        visited.add(node)
        stack.add(node)
        path.append(node)

        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                if cycle := dfs(neighbor):
                    return cycle
            elif neighbor in stack:
                cycle_start = path.index(neighbor)
                return path[cycle_start:] + [neighbor]

        path.pop()
        stack.remove(node)
        return None

    for node in nodes:
        if node not in visited:
            if cycle := dfs(node):
                return cycle
    return None


def validate_no_dependency_cycles(dependencies: list[TaskDependency]) -> None:
    """Raise DependencyCycleError if dependencies contain a cycle."""
    edges = [(dep.from_task, dep.to_task) for dep in dependencies]
    if cycle := find_cycle_path(edges):
        joined = " -> ".join(cycle)
        raise DependencyCycleError(f"Dependency cycle detected: {joined}")


def validate_plan(plan: Plan) -> None:
    """Validate structural rules for a plan before persistence."""
    if not plan.tasks:
        raise ValueError(
            "I couldn't find any actionable tasks in that brain dump. "
            "Try listing errands, deadlines, or appointments."
        )

    validate_no_dependency_cycles(plan.dependencies)

    task_ids = {task.id for task in plan.tasks}
    for dep in plan.dependencies:
        if dep.from_task not in task_ids:
            raise ValueError(f"Unknown dependency source task: {dep.from_task}")
        if dep.to_task not in task_ids:
            raise ValueError(f"Unknown dependency target task: {dep.to_task}")
