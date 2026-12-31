# DevFlow AI

**AI-Powered Software Engineering Workflow Management Platform**

DevFlow AI unifies the entire Software Development Life Cycle (SDLC) in one traceable, multi-agent platform:

> Requirements → User Stories → Backlog → Sprint Planning → Task Allocation → Development & Code Review → Testing & QA → Bug Investigation → CI/CD → Release Management → Sprint Retrospective

## Key Capabilities

- **End-to-End Traceability & Change Impact Analysis**: Links `REQ → US → TASK → TC → BUG → Release` with visual traceability matrix and non-destructive impact reporting when requirements change.
- **11 Specialized AI Agents + LangGraph Orchestrator**: Explicit `StateGraph` orchestration with structured `AgentMessage` history, project-scoped RAG retrieval, Pydantic-validated outputs, and human-in-the-loop `ApprovalRequest` gates before mutations.
  1. Requirement Analyst
  2. Product Owner Agent
  3. Scrum Master Agent
  4. Sprint Planner Agent
  5. Task Allocation Agent
  6. Code Reviewer Agent
  7. Test Engineer Agent
  8. Bug Investigator Agent
  9. CI/CD Analyst Agent
  10. Release Manager Agent
  11. Retrospective Analyst Agent
- **Honest AI Provider Abstraction**: Supports **Gemini API** (`GEMINI_API_KEY`), **OpenAI-compatible APIs** (`OPENAI_API_KEY`), and a clearly labelled **Mock AI Provider** (`deterministic-heuristic-v1 (MOCK)`) when no API key is configured.
- **Strict Backend RBAC**: Enforces permissions across `org_admin`, `project_manager`, `scrum_master`, `developer`, `qa_engineer`, and `viewer` roles on every API endpoint.
- **Real Database Metrics**: All dashboard KPIs, burndown, velocity, defect trends, test pass rates, and release readiness gates are computed live from SQLAlchemy ORM records.
- **Document Extraction & Isolated RAG**: Upload `.pdf`, `.docx`, `.txt`, or `.md` specs; extract text, chunk, index strictly inside `project_id`, and prevent cross-project context leakage.

## Architecture Notes

- **Database**: Primary target is **PostgreSQL 16** (configured in `docker-compose.yml` and `.env.example`, with Alembic setup in `backend/alembic`). For zero-dependency local dev/testing, `DATABASE_URL=sqlite:///./devflow_local.db` is supported seamlessly using portable SQLAlchemy 2.0 column types.
- **Background Processing**: **Redis 7 + Celery** worker configured in `docker-compose.yml`. When `USE_CELERY=false` (local mode without Redis), background tasks use a reliable local `ThreadPoolExecutor`.
- **Real-time Updates**: WebSocket endpoint `/ws/project:{project_id}` pushes live task, AI execution, and activity updates.

## Quickstart (Docker Compose — Full Stack)

```bash
cp .env.example .env
# Optional: set GEMINI_API_KEY in .env to switch from Mock AI to live Gemini
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Health / Readiness: `http://localhost:8000/health` and `http://localhost:8000/ready`

## Local Development (Without Docker)

```bash
# 1. Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=sqlite:///./devflow_local.db uvicorn app.main:app --reload --port 8000

# 2. Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

## Demo Seed Accounts

When `SEED_DEMO_DATA=true`, an isolated demo organization (**Acme Engineering Cloud**) is seeded with two projects (`APEX` and `PULSE`) and accounts for all 6 RBAC roles (password: `Password123!`):

| Role | Email |
| --- | --- |
| Org Admin | `admin@devflow.ai` |
| Project Manager | `pm@devflow.ai` |
| Scrum Master | `scrum@devflow.ai` |
| Developer | `dev@devflow.ai` |
| QA Engineer | `qa@devflow.ai` |
| Viewer | `viewer@devflow.ai` |

## Testing

```bash
cd backend && pytest -v
cd frontend && npm run build
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the AWS deployment blueprint, RBAC matrix, and multi-agent state graph details.
