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

from pathlib import Path
from typing import Any, Callable

EVAL_CONFIG_PATH = Path(__file__).resolve().parents[1] / "eval" / "eval_config.yaml"


def _load_dependency_validity_metric() -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Load the inline custom metric from eval_config.yaml for unit testing."""
    lines: list[str] = []
    in_function = False
    for line in EVAL_CONFIG_PATH.read_text().splitlines():
        if line.startswith("    custom_function: |"):
            in_function = True
            continue
        if in_function:
            if not line.strip():
                lines.append("")
                continue
            if line.startswith("      "):
                lines.append(line[6:])
            else:
                break

    namespace: dict[str, Any] = {}
    exec("\n".join(lines), namespace)
    return namespace["evaluate"]


def _plan_text(
    *,
    tasks: list[tuple[str, str]] | None = None,
    dependencies: list[tuple[str, str]] | None = None,
) -> str:
    lines = ["# Your BrainDump plan", "", "## Tasks"]
    for title, due in tasks or []:
        lines.append(f"- **{title}** — due {due}")
    if dependencies:
        lines.extend(["", "## Dependencies"])
        for src, dst in dependencies:
            lines.append(f"- {src} → {dst}")
    return "\n".join(lines)


def _instance(case_id: str, text: str) -> dict[str, Any]:
    return {
        "eval_case_id": case_id,
        "responses": [{"response": {"parts": [{"text": text}]}}],
    }


def test_eval_metric_scores_travel_dependencies() -> None:
    evaluate = _load_dependency_validity_metric()
    text = _plan_text(
        tasks=[("Renew passport", "2026-08-01"), ("Book flights to Lisbon", "2026-08-15")],
        dependencies=[("renew_passport", "book_flights")],
    )

    result = evaluate(_instance("travel_dependencies", text))

    assert result["score"] == 1
    assert "Passport prerequisite edge" in result["explanation"]


def test_eval_metric_scores_fixed_tax_date() -> None:
    evaluate = _load_dependency_validity_metric()
    text = _plan_text(tasks=[("File taxes", "2026-04-15")])

    result = evaluate(_instance("fixed_tax_date", text))

    assert result["score"] == 1


def test_eval_metric_fails_duplicate_dentist() -> None:
    evaluate = _load_dependency_validity_metric()
    text = _plan_text(
        tasks=[
            ("Call dentist", "TBD"),
            ("Attend dentist appointment", "TBD"),
        ]
    )

    result = evaluate(_instance("duplicate_dentist", text))

    assert result["score"] == 0
    assert "Expected one dentist task" in result["explanation"]


def test_eval_metric_scores_messy_noise_dump() -> None:
    evaluate = _load_dependency_validity_metric()
    text = _plan_text(
        tasks=[
            ("Renew passport", "2026-05-01"),
            ("Book flights to Japan", "2026-04-15"),
        ]
    )

    result = evaluate(_instance("messy_noise_dump", text))

    assert result["score"] == 1


def test_eval_metric_returns_zero_without_tasks_section() -> None:
    evaluate = _load_dependency_validity_metric()

    result = evaluate(
        _instance("ambiguous_dentist", "# Your BrainDump plan\n\nNo tasks here.")
    )

    assert result["score"] == 0
    assert "No tasks section" in result["explanation"]
