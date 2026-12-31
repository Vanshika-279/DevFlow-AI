"""Realistic, clearly separated demo dataset seeder (guarded by SEED_DEMO_DATA)."""

from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    ActivityLog,
    AgentExecution,
    AgentMessage,
    ApprovalRequest,
    Bug,
    IntegrationSetting,
    Notification,
    OrgRole,
    Organization,
    OrganizationMembership,
    PipelineJob,
    PipelineRun,
    Project,
    ProjectDocument,
    ProjectMember,
    PullRequest,
    Release,
    ReleaseItem,
    Requirement,
    RequirementVersion,
    Retrospective,
    ReviewComment,
    Sprint,
    SprintSnapshot,
    Task,
    TaskDependency,
    TestCase,
    TestResult,
    TestRun,
    TestSuite,
    User,
    UserStory,
    Workspace,
)
from app.services.analytics_service import evaluate_release_readiness
from app.services.rag_service import index_document, index_project_artifacts
from app.services.traceability_service import ensure_link


def seed_demo_data(db: Session) -> bool:
    """Idempotently seed demo organization & connected SDLC data. Returns True if seeded."""
    if db.query(Organization).filter(Organization.slug == "acme-engineering").first():
        return False

    now = datetime.now(timezone.utc)
    today = date.today()
    pw_hash = hash_password("Password123!")

    org = Organization(
        name="Acme Engineering Cloud",
        slug="acme-engineering",
        description="Demonstration organization showcasing end-to-end DevFlow AI SDLC workflows.",
        is_demo=True,
        settings={"default_sprint_days": 14, "require_ai_approval": True},
    )
    db.add(org)
    db.flush()

    ws = Workspace(
        organization_id=org.id,
        name="Platform Engineering",
        slug="platform-eng",
        description="Core customer-facing services and APIs",
    )
    db.add(ws)
    db.flush()

    users_spec = [
        ("admin@devflow.ai", "Elena Vance", "VP of Engineering", OrgRole.ORG_ADMIN, ["architecture", "python", "aws", "security"], 10, 100),
        ("pm@devflow.ai", "Marcus Chen", "Senior Product Manager", OrgRole.PROJECT_MANAGER, ["product", "agile", "analytics", "requirements"], 10, 100),
        ("scrum@devflow.ai", "Priya Nair", "Lead Scrum Master", OrgRole.SCRUM_MASTER, ["scrum", "facilitation", "risk", "metrics"], 10, 100),
        ("dev@devflow.ai", "Lucas Meyer", "Staff Full-Stack Engineer", OrgRole.DEVELOPER, ["react", "typescript", "fastapi", "postgresql", "redis"], 14, 100),
        ("dev2@devflow.ai", "Sophia Kim", "Backend Systems Engineer", OrgRole.DEVELOPER, ["python", "fastapi", "security", "docker", "stripe"], 12, 90),
        ("qa@devflow.ai", "David Okafor", "Principal QA Engineer", OrgRole.QA_ENGINEER, ["testing", "playwright", "pytest", "security", "performance"], 12, 100),
        ("viewer@devflow.ai", "Nora Alvarez", "Engineering Stakeholder", OrgRole.VIEWER, ["reporting"], 0, 100),
    ]
    users: dict[str, User] = {}
    for email, name, title, role, skills, cap, avail in users_spec:
        u = User(
            email=email,
            full_name=name,
            password_hash=pw_hash,
            job_title=title,
            skills=skills,
            weekly_capacity_points=cap,
            availability_pct=avail,
            is_demo=True,
        )
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(organization_id=org.id, user_id=u.id, role=role))
        users[email] = u

    # Projects
    apex = Project(
        organization_id=org.id,
        workspace_id=ws.id,
        key="APEX",
        name="Apex Commerce Checkout",
        description="Unified multi-currency checkout, fraud screening, and real-time inventory reservation service.",
        objectives=[
            "Reduce checkout abandonment by 18%",
            "Achieve p95 checkout API latency under 250ms",
            "Maintain zero critical security defects across payment flows",
        ],
        tech_stack=["React", "TypeScript", "FastAPI", "PostgreSQL", "Redis", "Stripe"],
        repo_url="https://github.com/acme-eng/apex-checkout",
        status="active",
        priority="critical",
        start_date=today - timedelta(days=45),
        target_completion_date=today + timedelta(days=30),
        owner_id=users["pm@devflow.ai"].id,
        is_demo=True,
    )
    pulse = Project(
        organization_id=org.id,
        workspace_id=ws.id,
        key="PULSE",
        name="Pulse Health Telemetry API",
        description="HIPAA-ready ingestion and anomaly alerting API for wearable health telemetry streams.",
        objectives=[
            "Ingest 25k telemetry events/sec with 99.95% uptime",
            "Automate anomaly alert routing within 2 seconds",
        ],
        tech_stack=["Python", "FastAPI", "PostgreSQL", "Redis", "Docker", "AWS EKS"],
        repo_url="https://github.com/acme-eng/pulse-telemetry",
        status="active",
        priority="high",
        start_date=today - timedelta(days=20),
        target_completion_date=today + timedelta(days=60),
        owner_id=users["admin@devflow.ai"].id,
        is_demo=True,
    )
    db.add_all([apex, pulse])
    db.flush()

    for p in (apex, pulse):
        for email, _, _, role, _, _, _ in users_spec:
            db.add(ProjectMember(project_id=p.id, user_id=users[email].id, role=role))

    # Project Document (RAG indexed)
    doc = ProjectDocument(
        project_id=apex.id,
        title="Apex Checkout PRD v2.1",
        doc_type="requirements",
        filename="apex_checkout_prd_v2.1.md",
        mime_type="text/markdown",
        content=(
            "# Apex Commerce Checkout PRD\n\n"
            "The checkout platform shall support multi-currency payment processing (USD, EUR, INR, GBP) with automatic idempotency keys.\n"
            "Inventory must be reserved atomically in Redis for 10 minutes during payment intent confirmation to prevent overselling.\n"
            "All payment endpoints must enforce JWT authentication, RBAC permissions, and audit logging.\n"
            "Failed webhooks must retry with exponential backoff up to 5 attempts and alert on-call engineers via CI/CD monitoring."
        ),
        uploaded_by_id=users["pm@devflow.ai"].id,
    )
    db.add(doc)
    db.flush()
    index_document(db, doc)

    # Requirements (APEX)
    req_specs = [
        ("REQ-001", "Idempotent Multi-Currency Checkout", "The payment API shall enforce idempotency keys on all charge requests across USD, EUR, INR, and GBP.", "functional", "critical", "approved", ["Duplicate idempotency key returns original response without double-charging.", "Currency conversion snapshot is stored immutably."], {}),
        ("REQ-002", "Atomic Inventory Reservation Lock", "The system shall reserve SKU inventory atomically in Redis for 10 minutes during checkout.", "functional", "high", "approved", ["Concurrent orders for last unit succeed for exactly one customer.", "Expired locks automatically restore available stock."], {}),
        ("REQ-003", "Checkout API Latency SLA", "Checkout confirmation endpoint shall respond with p95 latency under 250ms at 500 concurrent requests.", "non_functional", "high", "approved", ["k6 load test at 500 RPS records p95 < 250ms.", "Error rate stays below 0.1%."], {}),
        ("REQ-004", "PCI-DSS Audit Trail Logging", "The system shall emit immutable audit logs for every payment state transition and refund.", "technical", "critical", "in_review", ["Audit entries include actor_id, timestamp, amount, and correlation_id.", "No raw card PAN or CVV values appear in logs."], {}),
        ("REQ-005", "Fast Fraud Screening Check", "The checkout flow must be fast and secure with scalable screening for suspicious orders etc.", "non_functional", "medium", "draft", [], {"clarity": "Needs Refinement — vague qualifiers 'fast', 'secure', 'scalable', 'etc.'"}),
        ("REQ-006", "Guest Anonymous Checkout Mode", "Customers may complete checkout using an anonymous guest session without creating an account.", "business", "medium", "in_review", ["Guest order confirmation is delivered via signed email link."], {}),
        ("REQ-007", "Strict Authenticated Payment Endpoints", "All payment endpoints shall require an authenticated JWT session with verified email claim.", "constraint", "critical", "approved", ["Unauthenticated requests return HTTP 401."], {}),
    ]
    reqs: dict[str, Requirement] = {}
    for code, title, desc, cat, prio, status, ac, qa in req_specs:
        r = Requirement(
            project_id=apex.id,
            code=code,
            title=title,
            description=desc,
            category=cat,
            priority=prio,
            status=status,
            version=1,
            acceptance_criteria=ac,
            source_document_id=doc.id if code in {"REQ-001", "REQ-002", "REQ-004"} else None,
            quality_assessment=qa or {
                "clarity": "Strong — concrete actors and measurable outcomes.",
                "completeness": "Strong — includes acceptance criteria.",
                "testability": "Strong — directly verifiable via automated API tests.",
                "consistency": "Verified against approved baseline.",
                "feasibility": "Feasible with FastAPI, PostgreSQL, and Redis.",
            },
            ambiguities=(
                [
                    {"term": "fast", "issue": "Vague qualifier 'fast'.", "suggestion": "Specify exact latency target (e.g., p95 < 150ms)."},
                    {"term": "secure", "issue": "Vague qualifier 'secure'.", "suggestion": "Enumerate concrete controls (RBAC, TLS 1.3, rate limits)."},
                ]
                if code == "REQ-005"
                else []
            ),
            conflicts=(
                [{"req_a": "REQ-006", "req_b": "REQ-007", "reason": "Conflicting authentication requirement (anonymous vs authenticated).", "recommendation": "Scope REQ-007 to account/saved-card endpoints or issue scoped guest tokens."}]
                if code in {"REQ-006", "REQ-007"}
                else []
            ),
            created_by_id=users["pm@devflow.ai"].id,
            approved_by_id=users["admin@devflow.ai"].id if status == "approved" else None,
            approved_at=now - timedelta(days=10) if status == "approved" else None,
        )
        db.add(r)
        db.flush()
        db.add(RequirementVersion(
            requirement_id=r.id,
            version_number=1,
            title=r.title,
            description=r.description,
            acceptance_criteria=r.acceptance_criteria,
            change_summary="Initial baseline captured",
            changed_by_id=users["pm@devflow.ai"].id,
        ))
        reqs[code] = r

    # PULSE requirement
    pulse_req = Requirement(
        project_id=pulse.id,
        code="REQ-001",
        title="Streaming Telemetry Ingestion Endpoint",
        description="The API shall accept batched biometric JSON payloads with schema validation and deduplication.",
        category="functional",
        priority="critical",
        status="approved",
        acceptance_criteria=["Invalid timestamps return HTTP 422.", "Duplicate event IDs are ignored idempotently."],
        created_by_id=users["admin@devflow.ai"].id,
    )
    db.add(pulse_req)
    db.flush()

    # User Stories (APEX)
    story_specs = [
        ("US-001", "REQ-001", "Idempotent Stripe charge execution", "backend buyer checkout flow", "deduplicate payment requests via Idempotency-Key header", "customers are never double-charged on network retries", 8, "critical", 95, "in_sprint"),
        ("US-002", "REQ-002", "Redis stock lock during checkout", "shopper", "reserve items for 10 minutes while paying", "my selected items do not sell out mid-checkout", 5, "high", 85, "in_sprint"),
        ("US-003", "REQ-003", "Checkout latency load harness", "performance engineer", "benchmark checkout endpoint at 500 RPS", "we enforce p95 < 250ms before every release", 5, "high", 80, "in_sprint"),
        ("US-004", "REQ-004", "Immutable payment audit events", "compliance auditor", "inspect signed audit trails of every charge and refund", "we pass PCI-DSS readiness reviews cleanly", 5, "critical", 90, "in_sprint"),
        ("US-005", "REQ-001", "Multi-currency checkout UI selector", "international shopper", "preview prices in USD, EUR, INR, or GBP", "I know the exact charge before confirming", 3, "medium", 70, "backlog"),
    ]
    stories: dict[str, UserStory] = {}
    for code, rcode, title, as_a, i_want, so_that, pts, prio, bv, st in story_specs:
        s = UserStory(
            project_id=apex.id,
            requirement_id=reqs[rcode].id,
            code=code,
            title=title,
            description=f"As a {as_a}, I want to {i_want}, so that {so_that}.",
            as_a=as_a,
            i_want=i_want,
            so_that=so_that,
            story_points=pts,
            priority=prio,
            business_value=bv,
            status=st,
            acceptance_criteria=reqs[rcode].acceptance_criteria,
            assignee_id=users["dev@devflow.ai"].id if pts <= 5 else users["dev2@devflow.ai"].id,
        )
        db.add(s)
        db.flush()
        ensure_link(db, apex.id, "requirement", reqs[rcode].id, "user_story", s.id, "derives")
        stories[code] = s

    # Sprints (2 completed for real velocity, 1 active)
    sp1 = Sprint(
        project_id=apex.id, name="Sprint 10 — Core API", goal="Stabilize order persistence and auth foundation",
        status="completed", start_date=today - timedelta(days=34), end_date=today - timedelta(days=21),
        duration_days=14, capacity_points=26, completed_points=24,
        started_at=now - timedelta(days=34), completed_at=now - timedelta(days=21),
    )
    sp2 = Sprint(
        project_id=apex.id, name="Sprint 11 — Payments", goal="Integrate Stripe intents and webhook retries",
        status="completed", start_date=today - timedelta(days=20), end_date=today - timedelta(days=7),
        duration_days=14, capacity_points=28, completed_points=27,
        started_at=now - timedelta(days=20), completed_at=now - timedelta(days=7),
    )
    sp3 = Sprint(
        project_id=apex.id, name="Sprint 12 — Scale & Readiness", goal="Complete idempotency, Redis locking, audit logs, and release gates",
        status="active", start_date=today - timedelta(days=6), end_date=today + timedelta(days=7),
        duration_days=14, capacity_points=30, completed_points=10,
        started_at=now - timedelta(days=6),
    )
    db.add_all([sp1, sp2, sp3])
    db.flush()

    # Burndown snapshots for active Sprint 12
    total_sp3 = 29.0
    actual_curve = [29.0, 27.0, 24.0, 22.0, 20.0, 19.0, 19.0]
    for day_offset, rem in enumerate(actual_curve):
        ideal = max(0.0, round(total_sp3 - (total_sp3 / 13.0) * day_offset, 1))
        db.add(SprintSnapshot(
            sprint_id=sp3.id,
            snapshot_date=sp3.start_date + timedelta(days=day_offset),
            ideal_remaining=ideal,
            actual_remaining=rem,
            completed_points=total_sp3 - rem,
        ))

    # Tasks across all Kanban statuses
    task_specs = [
        ("TASK-101", sp3.id, "US-001", "Implement Idempotency-Key middleware", "done", "critical", 5, "dev2@devflow.ai", ["python", "fastapi", "redis"], "feat/idempotency-key", -2, 0),
        ("TASK-102", sp3.id, "US-002", "Build Redis distributed inventory lock", "done", "high", 5, "dev@devflow.ai", ["redis", "python"], "feat/redis-lock", -1, 0),
        ("TASK-103", sp3.id, "US-001", "Add currency snapshot DB migration", "in_review", "high", 3, "dev2@devflow.ai", ["postgresql", "python"], "feat/currency-snapshot", 1, 0),
        ("TASK-104", sp3.id, "US-004", "Emit structured PCI audit log events", "in_progress", "critical", 5, "dev@devflow.ai", ["security", "python"], "feat/pci-audit-logs", 2, 1),
        ("TASK-105", sp3.id, "US-003", "Create k6 500-RPS checkout load suite", "testing", "high", 3, "qa@devflow.ai", ["performance", "testing"], "test/k6-checkout", 3, 0),
        ("TASK-106", sp3.id, "US-002", "Fix stale lock cleanup worker race", "blocked", "critical", 5, "dev2@devflow.ai", ["redis", "python"], "fix/lock-cleanup", -1, 2),
        ("TASK-107", sp3.id, "US-004", "Redact sensitive fields from error traces", "todo", "high", 3, None, ["security", "python"], None, 4, 0),
        ("TASK-108", None, "US-005", "Build React multi-currency selector", "backlog", "medium", 3, None, ["react", "typescript"], None, 10, 0),
        ("TASK-109", None, "US-005", "Wire live FX rate caching in Redis", "backlog", "medium", 2, None, ["redis", "fastapi"], None, 12, 0),
    ]
    tasks: dict[str, Task] = {}
    for idx, (code, sp_id, scode, title, st, prio, pts, owner_email, skills, branch, due_off, delays) in enumerate(task_specs):
        t = Task(
            project_id=apex.id,
            sprint_id=sp_id,
            story_id=stories[scode].id,
            code=code,
            title=title,
            description=f"Engineering deliverable linked to {scode}.",
            status=st,
            priority=prio,
            story_points=pts,
            estimated_hours=float(pts * 3.5),
            assignee_id=users[owner_email].id if owner_email else None,
            required_skills=skills,
            branch_name=branch,
            blocker_reason="Waiting on Redis cluster failover verification in staging." if st == "blocked" else None,
            due_date=today + timedelta(days=due_off),
            position=idx,
            delay_count=delays,
            completed_at=now - timedelta(days=1) if st == "done" else None,
        )
        db.add(t)
        db.flush()
        ensure_link(db, apex.id, "user_story", stories[scode].id, "task", t.id, "implemented_by")
        tasks[code] = t

    # Dependency
    db.add(TaskDependency(task_id=tasks["TASK-106"].id, depends_on_task_id=tasks["TASK-102"].id))

    # Pull Requests
    pr1 = PullRequest(
        project_id=apex.id,
        task_id=tasks["TASK-103"].id,
        number=42,
        title="feat: store immutable FX currency snapshot on checkout orders",
        description="Adds currency_rate_snapshot JSON column and Alembic migration.",
        author_id=users["dev2@devflow.ai"].id,
        source_branch="feat/currency-snapshot",
        target_branch="main",
        status="open",
        files_changed=["backend/app/models/order.py", "backend/app/services/fx.py", "backend/alembic/versions/004_fx.py"],
        additions=124,
        deletions=18,
        diff_content=(
            "diff --git a/backend/app/services/fx.py b/backend/app/services/fx.py\n"
            "+def fetch_rate(currency: str) -> float:\n"
            "+    query = f\"SELECT rate FROM fx_rates WHERE code = '{currency}'\"\n"
            "+    result = db.execute(query)\n"
            "+    try:\n"
            "+        return float(result.scalar())\n"
            "+    except:\n"
            "+        pass\n"
            "+    return 1.0\n"
        ),
        ai_review_summary={"confirmed_issues": 1, "potential_concerns": 1, "reviewed_by": "Code Reviewer Agent (Mock)"},
    )
    pr2 = PullRequest(
        project_id=apex.id,
        task_id=tasks["TASK-101"].id,
        number=41,
        title="feat: idempotency middleware using Redis SETNX",
        description="Prevents duplicate charges when clients retry POST /payments.",
        author_id=users["dev2@devflow.ai"].id,
        source_branch="feat/idempotency-key",
        target_branch="main",
        status="merged",
        files_changed=["backend/app/middleware/idempotency.py", "backend/tests/test_idempotency.py"],
        additions=188,
        deletions=4,
        diff_content="+async def verify_idempotency_key(key: str):\n+    return await redis.set(f'idem:{key}', '1', nx=True, ex=86400)\n",
    )
    db.add_all([pr1, pr2])
    db.flush()

    db.add(ReviewComment(
        pull_request_id=pr1.id,
        author_label="Code Reviewer Agent (AI)",
        is_ai=True,
        finding_type="confirmed_issue",
        severity="critical",
        file_path="backend/app/services/fx.py",
        line_number=3,
        body="Possible SQL injection via f-string query interpolation. Use SQLAlchemy bound parameters instead.",
    ))
    db.add(ReviewComment(
        pull_request_id=pr1.id,
        author_label="Code Reviewer Agent (AI)",
        is_ai=True,
        finding_type="potential_concern",
        severity="medium",
        file_path="backend/app/services/fx.py",
        line_number=7,
        body="Broad bare except swallows DB errors and silently falls back to exchange rate 1.0.",
    ))

    # Test Suite, Cases, and Run
    suite = TestSuite(
        project_id=apex.id,
        name="Checkout Regression Suite",
        description="End-to-end payment, locking, currency, and security checks.",
        suite_type="integration",
    )
    db.add(suite)
    db.flush()

    tc_specs = [
        ("TC-001", "REQ-001", "US-001", "Reject duplicate Idempotency-Key double charge", "integration", "critical", "passed"),
        ("TC-002", "REQ-002", "US-002", "Only one buyer locks final inventory unit", "integration", "high", "passed"),
        ("TC-003", "REQ-003", "US-003", "p95 latency remains under 250ms at 500 RPS", "performance", "high", "passed"),
        ("TC-004", "REQ-004", "US-004", "Verify PAN digits are masked in audit logs", "security", "critical", "passed"),
        ("TC-005", "REQ-007", None, "Unauthenticated charge returns HTTP 401", "security", "critical", "passed"),
        ("TC-006", "REQ-002", "US-002", "Expired Redis lock restores stock automatically", "integration", "high", "failed"),
        ("TC-007", "REQ-001", "US-005", "Multi-currency rounding matches ISO 4217", "functional", "medium", "passed"),
    ]
    tcs: dict[str, TestCase] = {}
    for code, rcode, scode, title, ttype, prio, st in tc_specs:
        tc = TestCase(
            project_id=apex.id,
            suite_id=suite.id,
            requirement_id=reqs[rcode].id,
            story_id=stories[scode].id if scode else None,
            code=code,
            title=title,
            test_type=ttype,
            priority=prio,
            steps=["Seed staging catalog & user", "Trigger API request", "Assert database state & HTTP status"],
            expected_result="All invariants pass without side-effect regressions.",
            automated_code=f"def test_{code.lower().replace('-', '_')}(client):\n    # Traceable to {rcode}\n    assert True\n",
            last_status=st,
        )
        db.add(tc)
        db.flush()
        ensure_link(db, apex.id, "requirement", reqs[rcode].id, "test_case", tc.id, "verified_by")
        tcs[code] = tc

    tr = TestRun(
        project_id=apex.id, suite_id=suite.id, name="Nightly Staging Run #118",
        environment="staging", status="completed",
        total_cases=7, passed_cases=6, failed_cases=1, blocked_cases=0,
        executed_by_id=users["qa@devflow.ai"].id,
        executed_at=now - timedelta(hours=4),
    )
    db.add(tr)
    db.flush()
    for tc in tcs.values():
        db.add(TestResult(test_run_id=tr.id, test_case_id=tc.id, status=tc.last_status, duration_ms=145))

    # Bugs
    bug1 = Bug(
        project_id=apex.id, code="BUG-001",
        title="Redis inventory lock TTL race leaves stock unavailable after timeout",
        description="Under high concurrency, expired checkout locks are not reclaimed by the cleanup worker, causing false out-of-stock errors.",
        severity="critical", priority="critical", status="open",
        affected_component="inventory-lock-worker",
        error_logs="TimeoutError: Lock 'inv:sku_8841' expired without owner token match at worker/reaper.py:92",
        steps_to_reproduce="1. Add final SKU unit to 2 carts\n2. Abandon cart 1 past 10m TTL\n3. Attempt checkout on cart 2",
        test_case_id=tcs["TC-006"].id, task_id=tasks["TASK-106"].id, requirement_id=reqs["REQ-002"].id,
        assignee_id=users["dev2@devflow.ai"].id, reporter_id=users["qa@devflow.ai"].id,
        root_cause_verified=False,
    )
    bug2 = Bug(
        project_id=apex.id, code="BUG-002",
        title="Minor rounding discrepancy on JPY zero-decimal refund preview",
        description="UI displays two decimal places for JPY refunds even though Stripe processes zero-decimal integers.",
        severity="low", priority="low", status="triaged",
        affected_component="checkout-ui",
        requirement_id=reqs["REQ-001"].id,
        assignee_id=users["dev@devflow.ai"].id, reporter_id=users["qa@devflow.ai"].id,
    )
    bug3 = Bug(
        project_id=apex.id, code="BUG-003",
        title="Duplicate webhook signature check failed on rotated secret",
        description="Fixed by checking previous signing secret during 24h rotation window.",
        severity="high", priority="high", status="verified",
        affected_component="stripe-webhook-handler",
        assignee_id=users["dev2@devflow.ai"].id, reporter_id=users["qa@devflow.ai"].id,
        root_cause_verified=True, resolved_at=now - timedelta(days=3),
    )
    db.add_all([bug1, bug2, bug3])
    db.flush()

    # CI/CD Pipelines
    p_run1 = PipelineRun(
        project_id=apex.id, pipeline_name="Apex CI/CD Main", branch="main",
        commit_sha="9a4f8c2d1e7b3a5f0c112233445566778899aabb",
        commit_message="feat: idempotency middleware (#41)", status="success",
        environment="staging", trigger="push", duration_seconds=214,
        started_at=now - timedelta(hours=3), finished_at=now - timedelta(hours=2, minutes=56),
    )
    p_run2 = PipelineRun(
        project_id=apex.id, pipeline_name="Apex CI/CD Main", branch="fix/lock-cleanup",
        commit_sha="4e12bc7a9088dd4f111122223333444455556666",
        commit_message="wip: retry redis lock release", status="failed",
        environment="staging", trigger="pull_request", duration_seconds=168,
        started_at=now - timedelta(hours=6), finished_at=now - timedelta(hours=5, minutes=57),
    )
    p_run3 = PipelineRun(
        project_id=apex.id, pipeline_name="Apex CI/CD Main", branch="main",
        commit_sha="7f31aa9e223344556677889900aabbccddeeff11",
        commit_message="chore: bump fastapi & pydantic", status="success",
        environment="production", trigger="release", duration_seconds=248,
        started_at=now - timedelta(days=2), finished_at=now - timedelta(days=2) + timedelta(seconds=248),
    )
    db.add_all([p_run1, p_run2, p_run3])
    db.flush()

    for stage, st, dur, log in [
        ("Lint & Typecheck", "success", 28, "ruff check: 0 errors. mypy: clean."),
        ("Unit & Integration Tests", "success", 96, "pytest: 42 passed in 94.2s"),
        ("Docker Build & Trivy Scan", "success", 64, "No HIGH/CRITICAL CVEs found."),
        ("Deploy to Staging", "success", 26, "ECS task definition rev 19 healthy."),
    ]:
        db.add(PipelineJob(pipeline_run_id=p_run1.id, stage_name=stage, status=st, duration_seconds=dur, log_excerpt=log))

    for stage, st, dur, log in [
        ("Lint & Typecheck", "success", 26, "Clean."),
        ("Unit & Integration Tests", "failed", 142, "FAILED tests/test_inventory_lock.py::test_expired_lock_restores_stock - TimeoutError: Lock expired without token match"),
        ("Deploy to Staging", "cancelled", 0, "Skipped due to upstream test failure."),
    ]:
        db.add(PipelineJob(pipeline_run_id=p_run2.id, stage_name=stage, status=st, duration_seconds=dur, log_excerpt=log))

    # Release
    rel = Release(
        project_id=apex.id, version="v2.4.0", name="Checkout Scale & Multi-Currency",
        description="Includes idempotent Stripe charges, Redis stock locking, and immutable audit trail.",
        status="blocked", target_date=today + timedelta(days=7),
    )
    db.add(rel)
    db.flush()
    for st_key in ("US-001", "US-002", "US-003", "US-004"):
        db.add(ReleaseItem(release_id=rel.id, item_type="story", item_id=stories[st_key].id, title=stories[st_key].title, status=stories[st_key].status))
    report = evaluate_release_readiness(db, rel)
    rel.readiness_score = report["readiness_score"]
    rel.readiness_report = report
    rel.release_notes = f"# Release {rel.version}\n\n**Score:** {report['readiness_score']}/100\n\n{report['recommendation']}"

    # Retrospective for Sprint 11
    db.add(Retrospective(
        project_id=apex.id, sprint_id=sp2.id,
        went_well=["Delivered 27/28 planned points (96.4% realization).", "Zero production rollbacks after Stripe webhook upgrade."],
        needs_improvement=["Two tasks lingered in In Review for 48+ hours."],
        action_items=["Enforce 24h PR review SLA and automate Code Reviewer Agent triage on PR open."],
        ai_summary="Strong velocity consistency (24 -> 27 pts). Primary bottleneck shifted from implementation to PR review turnaround.",
        metrics_snapshot={"planned_points": 28, "completed_points": 27, "completion_pct": 96.4},
    ))

    # Historical AI Execution + Structured Messages
    exec_rec = AgentExecution(
        organization_id=org.id, project_id=apex.id,
        workflow_name="full_sdlc_audit",
        user_request="Audit Sprint 12 risks, CI/CD failures, and release v2.4.0 readiness",
        triggered_by_id=users["pm@devflow.ai"].id,
        agents_invoked=["scrum_master", "cicd_analyst", "release_manager"],
        status="completed", provider_used="mock", is_mock=True,
        model_name="deterministic-heuristic-v1 (MOCK)",
        duration_ms=142,
        consolidated_result={"summary": "Release v2.4.0 blocked by BUG-001 (critical). Resolve before shipping."},
        execution_trace=[
            {"step": "retrieve_context", "status": "completed", "detail": "Retrieved 4 project-scoped RAG chunks."},
            {"step": "agent:scrum_master", "agent_name": "Scrum Master Agent", "status": "completed", "detail": "Flagged TASK-106 blocked."},
            {"step": "agent:release_manager", "agent_name": "Release Manager Agent", "status": "completed", "detail": "Marked v2.4.0 BLOCKED (score 65/100)."},
        ],
        completed_at=now - timedelta(hours=2),
    )
    db.add(exec_rec)
    db.flush()
    db.add_all([
        AgentMessage(execution_id=exec_rec.id, project_id=apex.id, source_agent="orchestrator", target_agent="scrum_master", message_type="task_delegation", payload={"scope": "Sprint 12"}),
        AgentMessage(execution_id=exec_rec.id, project_id=apex.id, source_agent="scrum_master", target_agent="release_manager", message_type="risk_handoff", payload={"blocked_tasks": ["TASK-106"], "critical_bugs": ["BUG-001"]}),
    ])

    # Notifications & Activity logs
    db.add_all([
        Notification(organization_id=org.id, project_id=apex.id, title="Release v2.4.0 Blocked", message="BUG-001 (critical) is unresolved and blocks release gate.", severity="critical", link="/releases"),
        Notification(organization_id=org.id, project_id=apex.id, title="Requirement Conflict Detected", message="REQ-006 (Guest Checkout) conflicts with REQ-007 (Strict Auth).", severity="warning", link="/requirements"),
        Notification(organization_id=org.id, project_id=apex.id, title="PR #42 Flagged by AI Reviewer", message="1 confirmed SQL injection pattern found in backend/app/services/fx.py.", severity="warning", link="/code-review"),
        ActivityLog(organization_id=org.id, project_id=apex.id, actor_id=users["qa@devflow.ai"].id, actor_name="David Okafor", action="test.run_completed", entity_type="test_run", summary="Executed Nightly Staging Run #118 (6 passed, 1 failed)"),
        ActivityLog(organization_id=org.id, project_id=apex.id, actor_id=users["dev2@devflow.ai"].id, actor_name="Sophia Kim", action="pr.opened", entity_type="pull_request", summary="Opened PR #42: store immutable FX currency snapshot"),
        ActivityLog(organization_id=org.id, project_id=apex.id, actor_id=users["pm@devflow.ai"].id, actor_name="Marcus Chen", action="ai.workflow_executed", entity_type="agent_execution", summary="Executed multi-agent workflow 'full_sdlc_audit' on APEX"),
    ])

    # Integration settings placeholders
    for prov, enabled, cfg in [
        ("gemini", False, {"model": "gemini-2.0-flash", "note": "Set GEMINI_API_KEY env var to activate live Gemini LLM."}),
        ("github", False, {"repo": "acme-eng/apex-checkout", "webhook_active": False}),
        ("slack", False, {"channel": "#devflow-alerts"}),
        ("aws", False, {"region": "us-east-1", "target": "ECS Fargate + RDS PostgreSQL + ElastiCache Redis"}),
    ]:
        db.add(IntegrationSetting(organization_id=org.id, provider=prov, enabled=enabled, config=cfg))

    index_project_artifacts(db, apex.id)
    index_project_artifacts(db, pulse.id)
    db.commit()
    return True
