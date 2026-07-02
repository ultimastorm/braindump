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

import json
import os
from pathlib import Path

PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-east1")
APP_NAME = os.environ.get("BRAINDUMP_APP_NAME", "app")
SESSION_COOKIE = "braindump_session_id"
AGENT_SESSION_COOKIE = "braindump_agent_session_id"


def _load_agent_runtime_id() -> str:
    if env_id := os.environ.get("AGENT_RUNTIME_ID"):
        return env_id
    metadata_path = Path(__file__).resolve().parent.parent / "deployment_metadata.json"
    if metadata_path.exists():
        data = json.loads(metadata_path.read_text())
        runtime_id = data.get("remote_agent_runtime_id")
        if runtime_id and runtime_id != "None":
            return runtime_id
    return ""


AGENT_RUNTIME_ID = _load_agent_runtime_id()


def reasoning_engine_id() -> str:
    """Return the short reasoning engine ID from a full resource name."""
    if not AGENT_RUNTIME_ID:
        return ""
    if "/" in AGENT_RUNTIME_ID:
        return AGENT_RUNTIME_ID.rsplit("/", 1)[-1]
    return AGENT_RUNTIME_ID
