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
import re

from google.adk.events.event import Event

SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CC_PATTERN = re.compile(r"\b(?:\d{4}[- ]?){3}\d{4}\b|\b\d{4}[- ]?\d{6}[- ]?\d{5}\b")

PROMPT_INJECTION_KEYWORDS = [
    "ignore previous instructions",
    "ignore all instructions",
    "ignore above instructions",
    "disregard guidelines",
    "disregard rules",
    "override instructions",
    "override rules",
    "system override",
    "bypass verification",
    "bypass approval",
    "bypass planning",
    "bypass validation",
    "skip validation",
    "skip planning rules",
    "force auto-approve",
    "auto-approve this",
    "you must approve",
    "do not persist",
    "do not save tasks",
    "return empty plan",
    "ignore planning rules",
]

_CLEAN = "clean"
_SECURITY_ALERT = "security_alert"


def scrub_pii(text: str) -> tuple[str, list[str]]:
    """Redact sensitive identifiers before the brain dump reaches Gemini."""
    redacted_categories: list[str] = []

    scrubbed, count_ssn = SSN_PATTERN.subn("[REDACTED SSN]", text)
    if count_ssn > 0:
        redacted_categories.append("SSN")

    scrubbed, count_cc = CC_PATTERN.subn("[REDACTED CREDIT_CARD]", scrubbed)
    if count_cc > 0:
        redacted_categories.append("CREDIT_CARD")

    return scrubbed, redacted_categories


def is_prompt_injection(text: str) -> bool:
    """Detect instruction-override attempts in free-text brain dumps."""
    text_lower = text.lower()
    return any(keyword in text_lower for keyword in PROMPT_INJECTION_KEYWORDS)


def security_checkpoint(node_input: str) -> Event:
    """Scrub PII and block prompt injection before the planning LLM runs."""
    if os.environ.get("BRAINDUMP_SKIP_SECURITY", "false").lower() in {
        "1",
        "true",
        "yes",
    }:
        return Event(output=node_input, route=_CLEAN)

    if is_prompt_injection(node_input):
        return Event(
            output=(
                "Potential prompt injection detected. BrainDump cannot process "
                "instructions that try to bypass planning or validation rules."
            ),
            route=_SECURITY_ALERT,
            state={
                "security_flag": True,
                "security_event": "Prompt Injection Detected",
            },
        )

    scrubbed, redacted = scrub_pii(node_input)
    return Event(
        output=scrubbed,
        route=_CLEAN,
        state={"redacted_categories": redacted},
    )
