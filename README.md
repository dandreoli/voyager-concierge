# Voyager Concierge — Multi-Agent Trip & Itinerary Planner

A **100% synthetic** multi-agent concierge built with **Google Agent Development Kit (ADK) for Python** for the *AI in 5 Days* capstone assessment.

> **Security & Scope Notice:** All flights, hotels, activities, and weather data come from a strictly synthetic local catalog (`voyager_concierge/data/mock_catalog.py`). No external booking APIs, real user data, internal URLs, or credentials are included in this repository.

---

## Problem & Solution

- **Problem:** Planning a multi-day trip requires balancing flights, accommodation, local activities, weather, dietary/style preferences, and a hard budget — often forcing travelers to redo calculations and repeat preferences across sessions.
- **Solution:** **Voyager Concierge** coordinates specialized agents across a 3-tier Gemini model routing strategy, researches options in parallel, deterministically computes budgets via Python tools, iteratively refines drafts through a **Draft → Critic** loop, enforces **Human-in-the-Loop (HITL)** confirmation before high-value bookings, persists sessions in SQLite/PostgreSQL with automatic history compaction, actively scrubs PII via **Google Cloud DLP + local fallback**, and provisions cloud infrastructure declaratively with **Terraform**.

---

## Architecture

```mermaid
flowchart TD
    U["User"] --> G["Input Guardrail + Active PII Scrubber<br/>(Cloud DLP + Local Fallback)"]
    G --> C["voyager_concierge_root (LlmAgent)<br/>Dynamic Model Router (gemini-4-hydrogen / 3.8-flash / 4-neon)<br/>Memory Recall · Artifact Export · HITL Booking"]
    C -->|"Delegates trip planning"| S["trip_planning_pipeline (SequentialAgent)<br/>+ Post-Pipeline Context Compaction"]
    S --> P["parallel_research_agent (ParallelAgent)"]
    P --> F["flight_hotel_researcher (gemini-3.8-flash)<br/>search_flights · search_hotels"]
    P --> A["activity_weather_researcher (gemini-3.8-flash)<br/>search_activities · get_weather_forecast"]
    S --> L["itinerary_refinement_loop (LoopAgent, max 3)"]
    L --> D["itinerary_drafter (gemini-4-neon)<br/>calculate_trip_budget"]
    D --> R["budget_critic (gemini-4-neon)<br/>Validates budget & preferences"]
    R -->|"Needs revision (critic_feedback)"| D
    R -->|"Approved (exit_loop -> escalate=True)"| C
    C -->|"commit_trip_booking >= EUR 500"| H["ADK Human-in-the-Loop Gate<br/>(request_confirmation)"]
    H -->|"Approved / Rejected"| U
```

---

## Assessment Pillars Covered

| Pillar | Implementation | Key Files |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | 9 typed Python tools with Google-style docstrings, Pydantic v2 schemas, deterministic budget math, and guided structured error recovery (`status: "error"`, `error_code`, `supported_destinations`). | `voyager_concierge/schemas.py`, `voyager_concierge/tools/travel_tools.py`, `voyager_concierge/tools/planning_tools.py` |
| **2. Context & Memory** | Persistent `DatabaseSessionService` (async SQLite locally, PostgreSQL/Spanner via `SESSION_DB_URL`, or `VertexAiSessionService`), automatic history compaction (`EventsCompactionConfig`: sliding window + token threshold) + `ContextCacheConfig` + post-pipeline state compaction (`compact_pipeline_state_callback`), cross-session `user:preferences`, and async episodic memory consolidation (`persist_session_to_memory`). | `voyager_concierge/memory/session_memory.py`, `voyager_concierge/agent.py` |
| **3. Orchestration & Logic** | Coordinator + `SequentialAgent` + `ParallelAgent` + `LoopAgent` (`exit_loop`), **Strategic Multi-Tier Model Routing** (`gemini-3.8-flash` fast tier, `gemini-4-hydrogen` coordinator tier, `gemini-4-neon` reasoning tier + dynamic runtime complexity escalation in `routing.py`), and explicit **Human-in-the-Loop (HITL)** execution hooks (`FunctionTool(require_confirmation=...)` + `tool_context.request_confirmation`). | `voyager_concierge/routing.py`, `voyager_concierge/tools/planning_tools.py`, `voyager_concierge/sub_agents/` |
| **4. Observability & Tracing** | Structured JSON logs with OpenTelemetry `trace_id`/`span_id`, configurable OTLP span exporter, intent-vs-outcome tool callbacks, **Active PII Scrubbing Pipeline** (`google-cloud-dlp` `DlpServiceClient.deidentify_content` + deterministic local redactor scrubbing prompts, state, memory, and logs before storage), 31 `pytest` tests, and ADK `evalset.json`. | `voyager_concierge/observability/pii_redactor.py`, `voyager_concierge/observability/callbacks.py`, `tests/`, `evals/` |
| **5. Infrastructure & CI/CD** | Declarative **Terraform** IaC (`terraform/` — Cloud Run v2, least-privilege IAM Service Account, Artifact Registry, Secret Manager `SESSION_DB_URL`, Cloud DLP/Trace APIs), multi-stage non-root `Dockerfile`, and GitHub Actions CI (`ruff` + `pytest` + `terraform fmt/validate` + `docker build` + conditional `adk eval`). | `terraform/`, `Dockerfile`, `.github/workflows/ci.yml`, `.env.example` |

---

## Quickstart (Local Development)

### 1. Install dependencies
```bash
uv sync
cp .env.example .env
# Edit .env and set GOOGLE_API_KEY (or enable Vertex AI)
```

### 2. Run lint & 31 unit/integration tests (no API key required)
```bash
make lint
make test
```

### 3. Launch ADK Web UI (with persistent SQLite session DB)
```bash
make web
```

### 4. Run ADK Evaluation Suite
```bash
make eval
```

---

## Declarative Infrastructure Deployment (Terraform)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your GCP project_id and container_image URI
terraform init
terraform plan
terraform apply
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
├── terraform/
│   ├── main.tf
│   ├── outputs.tf
│   ├── terraform.tfvars.example
│   ├── variables.tf
│   └── versions.tf
├── tests/
│   ├── test_architecture.py
│   ├── test_callbacks.py
│   ├── test_memory_persistence.py
│   ├── test_pii_redaction.py
│   ├── test_routing_and_hitl.py
│   └── test_tools.py
└── voyager_concierge/
    ├── __init__.py
    ├── agent.py
    ├── config.py
    ├── routing.py
    ├── schemas.py
    ├── data/mock_catalog.py
    ├── memory/session_memory.py
    ├── observability/
    │   ├── callbacks.py
    │   ├── logging_config.py
    │   ├── pii_redactor.py
    │   └── tracing.py
    ├── sub_agents/
    │   ├── planner_loop.py
    │   └── researchers.py
    └── tools/
        ├── planning_tools.py
        └── travel_tools.py
```
