# DevFlow AI — System Architecture

## High-Level Components

```text
React 18 + TypeScript + Vite (Tailwind CSS, TanStack Query, Zustand, Recharts, React Flow)
        │  REST (/api/v1/*) + WebSocket (/ws/project:{id})
        ▼
FastAPI Backend (Pydantic v2, JWT Auth, RBAC, Structured JSON Logging, Health/Ready)
        ├── LangGraph StateGraph Multi-Agent Orchestrator (11 Specialized Agents)
        │      ├── Project-Scoped RAG Retriever (DocumentChunk embeddings)
        │      ├── LLM Provider Abstraction (Gemini / OpenAI-compatible / Mock)
        │      └── Human-in-the-Loop Approval Gate (ApprovalRequest)
        ├── SQLAlchemy 2.0 + Alembic (PostgreSQL 16 primary, SQLite dev fallback)
        └── Celery + Redis 7 (background execution; ThreadPoolExecutor fallback)
```

## Multi-Agent Safety & Honesty Guardrails

- **No silent LLM impersonation**: When no API key is configured, `MockAIProvider` explicitly returns `is_mock: true` and renders a warning badge across the UI.
- **No automatic destructive mutations**: Requirement extraction, story creation, task assignments, and drafted tests are staged in `ApprovalRequest` until a PM/Scrum Master/Admin approves them.
- **Code review disclaimer**: Static/LLM findings distinguish `confirmed_issue` vs `potential_concern` and explicitly state that automated review does not guarantee correctness or security.
- **No untrusted code execution**: Generated unit tests are returned as reviewable source code and never executed on the application server.
- **Bug investigation honesty**: Suspected root causes are explicitly marked **UNVERIFIED** until confirmed by an engineer.

## AWS-Ready Deployment Blueprint

- **Compute**: Amazon ECS Fargate services for `backend`, `celery-worker`, and `frontend` behind an Application Load Balancer (ALB) with HTTPS via ACM.
- **Database**: Amazon RDS for PostgreSQL 16 (Multi-AZ) with automated snapshots and Secrets Manager credentials.
- **Cache/Broker**: Amazon ElastiCache for Redis 7.
- **Storage**: Amazon S3 (private encrypted bucket) for uploaded PDF/DOCX requirement specs.
- **Observability**: Structured JSON logs routed to Amazon CloudWatch Logs with `X-Request-ID` correlation headers.
- **CI/CD**: GitHub Actions (`.github/workflows/ci.yml`) running `pytest`, `vite build`, and container builds prior to ECR push and rolling ECS deployment.
