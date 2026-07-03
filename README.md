# BrainDump

**Kaggle Capstone — Concierge track** · [5-Day AI Agents: Intensive Vibe Coding](https://www.kaggle.com/learn-guide/5-day-agents-vibecoding)

Turn a chaotic life-admin brain dump into a **dependency-aware execution plan** with phased deadlines, a **Due Today** view, optional calendar export, and human-in-the-loop date clarification.

**Live demo:** https://braindump-web-761717655894.us-east1.run.app  
**Demo video:** https://youtu.be/ya9pUAIz4hM  
**Source code:** https://github.com/ultimastorm/braindump

Built with [Google ADK](https://adk.dev/) and [`agents-cli`](https://google.github.io/agents-cli/) **0.6.1** (pinned).

---

## Problem & value

People keep errands, deadlines, and vague todos in their heads or scattered notes. BrainDump accepts unstructured text (e.g. *“renew passport, book flights to Lisbon, dentist sometime, file taxes before April 15”*) and produces:

- Structured tasks with inferred or explicit due dates
- A **dependency graph** (e.g. passport → international flights)
- A phased plan: **Today · This week · Later**
- Persistent tasks in Firestore, surfaced in a simple web UI

---

## Architecture

One Git repo, **two deployables** (BFF pattern from the course expense-agent sample):

```mermaid
flowchart LR
  User[Browser] --> Web["braindump-web<br/>Cloud Run (public)"]
  Web -->|Vertex SDK| AR["Agent Runtime<br/>braindump agent"]
  Web --> FS[(Firestore<br/>tasks + plans)]
  AR --> Gemini[Gemini on Vertex]
  AR -->|MCP / fallback| FS
```

| Component | Path | Deploy target | Role |
|-----------|------|---------------|------|
| ADK agent | `app/braindump_agent/` | **Agent Runtime** | Workflow: parse → security → plan → validate → HITL → persist |
| Agent HTTP | `app/fast_api_app.py` | Bundled with agent | ADK `/run_sse`, sessions (not used by public UI) |
| Public UI + BFF | `braindump-web/` | **Cloud Run** | HTML UI; calls Agent Runtime server-side only |
| Task store | Firestore `tasks`, `plans` | GCP | Shared persistence for agent writes and web reads |

The browser **never** calls Agent Runtime or Firestore directly.

### Agent workflow

```
START → parse_brain_dump → security_checkpoint → generate_plan → validate_plan
      → clarify_ambiguous_dates (HITL) → persist_plan (MCP) → format_response
```

---

## Course concepts demonstrated

| Concept | Implementation |
|---------|----------------|
| ADK workflow | `app/braindump_agent/agent.py` |
| Tools | `tools.py`, `task_store.py` |
| MCP | `mcp_server/` (stdio task server; direct-store fallback in production) |
| Sessions | Agent Runtime + `VertexAiSessionService` in web BFF |
| Human-in-the-loop | `hitl.py` — clarify ambiguous dates before save |
| Evaluation | `tests/eval/` — custom `dependency_validity` metric, 9 cases |
| Deployment | Agent Runtime + public Cloud Run web app |
| Security | BFF, Firestore deny-all rules, prompt-injection block, PII scrub |

---

## Project structure

```
braindump/
├── app/
│   ├── braindump_agent/     # Agent logic (workflow, models, security, HITL, store)
│   ├── fast_api_app.py      # Scaffold agent HTTP API (preserve)
│   └── app_utils/
├── braindump-web/           # FastAPI BFF + HTML UI → Cloud Run
├── mcp_server/              # MCP wrapper over task store
├── tests/
│   ├── unit/
│   ├── integration/
│   └── eval/                # datasets + eval_config.yaml
├── deployment/              # Firestore rules, terraform stubs
├── artifacts/grade_results/ # Latest eval report (committed for judges)
├── deployment_metadata.json # Agent Runtime ID after deploy
├── agents-cli-manifest.yaml
└── pyproject.toml
```

---

## Requirements

- **Python** 3.11+
- **[uv](https://docs.astral.sh/uv/)** — dependency management
- **[agents-cli](https://google.github.io/agents-cli/)** 0.6.1 — `uv tool install google-agents-cli==0.6.1`
- **Google Cloud SDK** — for deploy (`gcloud`)
- GCP project with **Vertex AI**, **Agent Runtime**, and **Firestore** enabled
- Application Default Credentials or a service account for local/dev use

Do **not** commit `.env`, API keys, or service-account JSON. See `.gitignore`.

---

## Quick start (local agent)

```bash
cd braindump
uvx google-agents-cli setup   # once: CLI + skills
agents-cli install
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=your-project-id
export GOOGLE_CLOUD_LOCATION=us-east1

agents-cli playground         # ADK dev UI → http://localhost:8080
```

Edit the workflow in `app/braindump_agent/agent.py`. The playground auto-reloads on save.

---

## Local web app (BFF + UI)

```bash
cd braindump/braindump-web
uv pip install -e .   # or install deps from pyproject.toml

export GOOGLE_CLOUD_PROJECT=your-project-id
export GOOGLE_CLOUD_LOCATION=us-east1
# After agents-cli deploy, either:
export AGENT_RUNTIME_ID=projects/.../reasoningEngines/...
# or rely on ../deployment_metadata.json

uvicorn main:app --reload --port 8080
```

Open http://localhost:8080 — paste a brain dump, view plan, Due Today, export `.ics`.

---

## Tests

From repo root:

```bash
cd braindump
uv sync --group dev
uv run pytest tests/ braindump-web/test_*.py
```

Integration tests that call Gemini may be flaky when run in parallel; unit and BFF tests are fully mocked.

---

## Evaluation

Custom metric **`dependency_validity`** checks task extraction and dependency edges (passport → travel, tax dates, deduplication, etc.).

**Important:** always pass the BrainDump dataset and skip flags for local eval:

```bash
cd braindump
BRAINDUMP_SKIP_HITL=true \
BRAINDUMP_SKIP_SECURITY=true \
BRAINDUMP_TASK_STORE=memory \
  agents-cli eval run \
    --dataset tests/eval/datasets/braindumps.json \
    --config tests/eval/eval_config.yaml
```

Latest committed results: `artifacts/grade_results/results_20260703_113631.html`  
**9 cases · mean score 0.89** (8/9 pass; `duplicate_dentist` is a known LLM dedup gap).

Default `basic-dataset.json` is scaffold boilerplate and is **not** used for this project.

---

## Deployment

Region: **`us-east1`** (align agent, web, and Firestore).

### 1. Agent → Agent Runtime

```bash
cd braindump
gcloud config set project YOUR_PROJECT_ID

agents-cli deploy \
  --deployment-target agent_runtime \
  --region us-east1 \
  --min-instances 0 \
  --max-instances 1 \
  --memory 1Gi
```

Writes `deployment_metadata.json` with `remote_agent_runtime_id`.

### 2. Web → Cloud Run (public demo)

```bash
cd braindump/braindump-web
gcloud run deploy braindump-web \
  --source . \
  --region us-east1 \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 2 \
  --memory 512Mi \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID,GOOGLE_CLOUD_LOCATION=us-east1,AGENT_RUNTIME_ID=projects/.../reasoningEngines/..."
```

Grant the Cloud Run service account Firestore access and permission to call Agent Runtime.

### 3. Firestore rules

Deploy deny-all client rules so only server SDKs can read/write:

```bash
firebase deploy --only firestore:rules
# or use rules in deployment/firestore.rules
```

---

## Web API (BFF)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | HTML UI |
| `POST` | `/api/plan` | Submit brain dump → plan or HITL prompt |
| `POST` | `/api/plan/resume` | Answer ambiguous-date clarification |
| `GET` | `/api/plan` | Reload persisted plan |
| `GET` | `/api/due-today` | Tasks due today or overdue |
| `POST` | `/api/tasks/{id}/done` | Mark task complete |
| `DELETE` | `/api/tasks/{id}` | Delete task + prune dependencies |
| `DELETE` | `/api/session` | Clear all tasks for browser session |
| `GET` | `/api/export.ics` | Download calendar file for dated tasks |

Session identity is a signed HTTP-only cookie (UUID); no user login required for the demo.

---

## Security

- **BFF:** Agent Runtime is not exposed to the browser; only the web service account calls it.
- **Firestore:** Client SDK access denied (`deployment/firestore.rules`).
- **Input guard:** `security_checkpoint` blocks prompt-injection phrases and redacts SSN/credit-card patterns before the planning LLM runs.
- **Validation:** Empty/gibberish dumps and dependency cycles are rejected before persist.
- **Disclaimer:** UI footer warns this is a demo — do not paste highly sensitive data.

---

## Environment variables

| Variable | Used by | Purpose |
|----------|---------|---------|
| `GOOGLE_CLOUD_PROJECT` | Agent, web | GCP project ID |
| `GOOGLE_CLOUD_LOCATION` | Agent, web | Region (`us-east1` for deploy) |
| `AGENT_RUNTIME_ID` | Web BFF | Full reasoning engine resource name |
| `BRAINDUMP_SKIP_HITL` | Agent | `true` for eval/tests — skip date clarification |
| `BRAINDUMP_SKIP_SECURITY` | Agent | `true` for eval/tests — skip injection check |
| `BRAINDUMP_TASK_STORE` | Agent | `memory` for local eval; default `firestore` in prod |
| `BRAINDUMP_USE_MCP` | Agent | `false` to persist via direct store |
| `BRAINDUMP_MODEL` | Agent | Override model (default `gemini-2.5-flash`) |

---

## Common commands

| Command | Description |
|---------|-------------|
| `agents-cli install` | Install Python dependencies |
| `agents-cli playground` | Local ADK dev server |
| `agents-cli lint` | Ruff + type checks |
| `agents-cli deploy` | Deploy agent to Agent Runtime |
| `uv run pytest tests/ braindump-web/test_*.py` | Run tests |

---

## License

Apache 2.0 — see file headers in source.
