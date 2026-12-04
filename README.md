# Voyager Concierge — Multi-Agent Trip & Itinerary Planner

A **100% synthetic** multi-agent concierge built with **Google Agent Development Kit (ADK) for Python** for the *AI in 5 Days* capstone assessment.

> **Security & Scope Notice:** All flights, hotels, activities, and weather data come from a strictly synthetic local catalog (`voyager_concierge/data/mock_catalog.py`). No external booking APIs, real user data, internal URLs, or credentials are included in this repository.

---

## Problem & Solution

- **Problem:** Planning a multi-day trip requires balancing flights, accommodation, local activities, weather, dietary/style preferences, and a hard budget — often forcing travelers to redo calculations and repeat preferences across sessions.
- **Solution:** **Voyager Concierge** coordinates specialized agents that research options in parallel, deterministically compute budgets via Python tools, iteratively refine drafts through a **Draft → Critic** loop until budget and preference constraints are satisfied, remember user preferences across sessions, and export the final itinerary as a Markdown artifact.

---

## Architecture

```mermaid
flowchart TD
    U["User"] --> C["voyager_concierge_root (LlmAgent)<br/>Guardrails · Memory Recall · Artifact Export"]
    C -->|"Delegates trip planning"| S["trip_planning_pipeline (SequentialAgent)"]
    S --> P["parallel_research_agent (ParallelAgent)"]
    P --> F["flight_hotel_researcher<br/>search_flights · search_hotels"]
    P --> A["activity_weather_researcher<br/>search_activities · get_weather_forecast"]
    S --> L["itinerary_refinement_loop (LoopAgent, max 3)"]
    L --> D["itinerary_drafter<br/>calculate_trip_budget"]
    D --> R["budget_critic<br/>Validates budget & preferences"]
    R -->|"Needs revision (critic_feedback)"| D
    R -->|"Approved (exit_loop -> escalate=True)"| C
    C -->|"Grounded itinerary + budget breakdown"| U
```

---

## Assessment Pillars Covered

| Pillar | Implementation | Key Files |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | 8 typed Python tools with Google-style docstrings, Pydantic v2 schemas, deterministic budget math, and structured error dicts (`status: "error"`, `error_code`) instead of raw exceptions. | `voyager_concierge/schemas.py`, `voyager_concierge/tools/travel_tools.py`, `voyager_concierge/tools/planning_tools.py` |
| **2. Context & Memory** | Shared session state via `output_key`, user-scoped cross-session preferences (`user:preferences`), long-term episodic memory (`MemoryService` + `persist_session_to_memory` callback + `load_memory`), and Markdown artifact export (`save_artifact`). | `voyager_concierge/memory/session_memory.py`, `voyager_concierge/tools/planning_tools.py` |
| **3. Orchestration & Logic** | Coordinator (`LlmAgent`) + `SequentialAgent` + `ParallelAgent` fan-out + `LoopAgent` (Draft → Critic with `exit_loop` escalation) + `before_model_callback` input guardrails. | `voyager_concierge/agent.py`, `voyager_concierge/sub_agents/researchers.py`, `voyager_concierge/sub_agents/planner_loop.py` |
| **4. Observability & Tracing** | Structured JSON logs enriched with OpenTelemetry `trace_id`/`span_id`, configurable OTLP span exporter, per-tool latency & error telemetry callbacks, 19 `pytest` unit/architecture tests, and ADK `evalset.json`. | `voyager_concierge/observability/`, `tests/`, `evals/` |
| **5. Infrastructure & CI/CD** | Multi-stage non-root `Dockerfile` with `HEALTHCHECK`, Cloud Run deployment script (`--no-allow-unauthenticated`, Vertex AI ADC), `.env.example`, and GitHub Actions CI (Ruff + pytest + Docker build + optional ADK eval). | `Dockerfile`, `deploy/deploy_cloud_run.sh`, `.github/workflows/ci.yml`, `.env.example` |

---

## Quickstart (Local Development)

### Prerequisites
- Python **3.11+** (recommended **3.12**) and [`uv`](https://docs.astral.sh/uv/)
- Either a **Google AI Studio API Key** (`GOOGLE_API_KEY`) or a **Google Cloud Project** with Vertex AI enabled.

### 1. Install dependencies
```bash
uv sync
```

### 2. Configure environment variables
```bash
cp .env.example .env
# Edit .env and set GOOGLE_API_KEY (or enable Vertex AI)
```

### 3. Run unit & architecture tests (no API key required)
```bash
make lint
make test
```

### 4. Run the agent interactively
```bash
# ADK Web UI (http://127.0.0.1:8000)
make web

# Or interactive CLI
make run
```

Try prompts such as:
- *"Remember that I am vegetarian and prefer boutique hotels."*
- *"Plan a 3-night spring trip to Lisbon from MIL with a 950 EUR budget."*
- *"Export this itinerary as a Markdown file."*

### 5. Run ADK Evaluation Suite
```bash
make eval
```

---

## Docker & Cloud Run Deployment

### Build & run locally with Docker
```bash
docker build -t voyager-concierge:local .
docker run --rm -p 8080:8080 --env-file .env voyager-concierge:local
```

### Deploy to Google Cloud Run
```bash
chmod +x deploy/deploy_cloud_run.sh
export GCP_PROJECT_ID="your-gcp-project-id"
export GCP_REGION="us-central1"
./deploy/deploy_cloud_run.sh
```

---

## Project Structure

```text
.
├── .env.example
├── .github/workflows/ci.yml
├── Dockerfile
├── Makefile
├── pyproject.toml
├── deploy/
│   └── deploy_cloud_run.sh
├── evals/
│   ├── test_config.json
│   └── trip_planning.evalset.json
├── tests/
│   ├── test_architecture.py
│   ├── test_callbacks.py
│   └── test_tools.py
└── voyager_concierge/
    ├── __init__.py
    ├── agent.py
    ├── config.py
    ├── schemas.py
    ├── data/mock_catalog.py
    ├── memory/session_memory.py
    ├── observability/
    │   ├── callbacks.py
    │   ├── logging_config.py
    │   └── tracing.py
    ├── sub_agents/
    │   ├── planner_loop.py
    │   └── researchers.py
    └── tools/
        ├── planning_tools.py
        └── travel_tools.py
```
