"""Comprehensive integration tests for DevFlow AI backend."""

import os
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_devflow.db"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["AI_PROVIDER"] = "mock"
os.environ["LOG_JSON"] = "false"

from app.main import app  # noqa: E402
from app.core.database import Base, engine  # noqa: E402


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    if os.path.exists("test_devflow.db"):
        os.remove("test_devflow.db")


def _login(client: TestClient, email: str, password: str = "Password123!") -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def test_health_and_readiness(client: TestClient):
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["ai_is_mock"] is True
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["database"] == "connected"


def test_auth_login_refresh_and_rbac(client: TestClient):
    admin = _login(client, "admin@devflow.ai")
    viewer = _login(client, "viewer@devflow.ai")
    admin_hdr = {"Authorization": f"Bearer {admin['access_token']}"}
    viewer_hdr = {"Authorization": f"Bearer {viewer['access_token']}"}

    # Refresh token rotation
    ref = client.post("/api/v1/auth/refresh", json={"refresh_token": admin["refresh_token"]})
    assert ref.status_code == 200
    # Old refresh token must be revoked
    ref_old = client.post("/api/v1/auth/refresh", json={"refresh_token": admin["refresh_token"]})
    assert ref_old.status_code == 401

    projects = client.get("/api/v1/projects", headers=admin_hdr).json()
    assert len(projects) >= 2
    apex_id = next(p["id"] for p in projects if p["key"] == "APEX")

    # Viewer can view, cannot create requirements
    assert client.get(f"/api/v1/projects/{apex_id}/requirements", headers=viewer_hdr).status_code == 200
    deny = client.post(
        f"/api/v1/projects/{apex_id}/requirements",
        headers=viewer_hdr,
        json={"title": "Unauthorized req", "description": "Viewer should be denied."},
    )
    assert deny.status_code == 403


def test_dashboard_metrics_from_real_db(client: TestClient):
    pm = _login(client, "pm@devflow.ai")
    hdr = {"Authorization": f"Bearer {pm['access_token']}"}
    metrics = client.get("/api/v1/dashboard/metrics", headers=hdr)
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["kpis"]["active_projects"] >= 2
    assert len(body["charts"]["velocity"]) >= 2
    assert len(body["charts"]["burndown"]) >= 3


def test_requirements_traceability_and_impact(client: TestClient):
    pm = _login(client, "pm@devflow.ai")
    hdr = {"Authorization": f"Bearer {pm['access_token']}"}
    apex = next(p for p in client.get("/api/v1/projects", headers=hdr).json() if p["key"] == "APEX")

    matrix = client.get(f"/api/v1/projects/{apex['id']}/requirements/traceability/matrix", headers=hdr)
    assert matrix.status_code == 200
    assert matrix.json()["summary"]["total_requirements"] >= 7

    req_res = client.post(
        f"/api/v1/projects/{apex['id']}/requirements",
        headers=hdr,
        json={
            "title": "Webhook Retry Backoff",
            "description": "The system shall retry failed webhooks with exponential backoff up to 5 times.",
            "category": "functional",
            "priority": "high",
            "acceptance_criteria": ["5 retries logged before dead-letter queue."],
        },
    )
    assert req_res.status_code == 201
    req = req_res.json()

    upd = client.patch(
        f"/api/v1/projects/{apex['id']}/requirements/{req['id']}",
        headers=hdr,
        json={"description": "Retry up to 6 times.", "change_summary": "Increased retry limit"},
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2
    assert "change_impact" in upd.json()


def test_agile_move_validation_and_multi_agent_orchestrator(client: TestClient):
    pm = _login(client, "pm@devflow.ai")
    hdr = {"Authorization": f"Bearer {pm['access_token']}"}
    apex = next(p for p in client.get("/api/v1/projects", headers=hdr).json() if p["key"] == "APEX")

    # Test invalid task status
    tasks = client.get(f"/api/v1/projects/{apex['id']}/agile/tasks", headers=hdr).json()
    bad_move = client.post(
        f"/api/v1/projects/{apex['id']}/agile/tasks/{tasks[0]['id']}/move",
        headers=hdr,
        json={"status": "nonexistent_status", "position": 0},
    )
    assert bad_move.status_code == 400

    # Test 11 specialized agents registry
    agents_res = client.get("/api/v1/ai/agents", headers=hdr)
    assert agents_res.status_code == 200
    assert len(agents_res.json()["agents"]) == 11

    # Run LangGraph multi-agent orchestrator
    orch = client.post(
        "/api/v1/ai/orchestrate",
        headers=hdr,
        json={
            "project_id": apex["id"],
            "user_request": "Review requirements, generate stories, and check release readiness",
            "workflow_name": "requirements_to_backlog",
        },
    )
    assert orch.status_code == 201
    ex = orch.json()
    assert ex["is_mock"] is True
    assert len(ex["messages"]) >= 4
    assert ex["status"] in {"completed", "awaiting_approval"}

    # Check approval queue
    approvals = client.get(f"/api/v1/ai/approvals?project_id={apex['id']}", headers=hdr).json()
    pending = [a for a in approvals if a["status"] == "pending"]
    assert len(pending) >= 1
    dec = client.post(
        f"/api/v1/ai/approvals/{pending[0]['id']}/decide",
        headers=hdr,
        json={"decision": "approved", "review_note": "Approved by PM test"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"


def test_cross_project_rag_isolation(client: TestClient):
    pm = _login(client, "pm@devflow.ai")
    hdr = {"Authorization": f"Bearer {pm['access_token']}"}
    projects = client.get("/api/v1/projects", headers=hdr).json()
    pulse = next(p for p in projects if p["key"] == "PULSE")

    rag = client.post(
        "/api/v1/ai/rag/search",
        headers=hdr,
        json={"project_id": pulse["id"], "query": "Stripe idempotency checkout Redis"},
    )
    assert rag.status_code == 200
    # Must never return APEX documents inside PULSE scope
    refs = [r["source_ref"] for r in rag.json()["results"]]
    assert not any("Apex" in ref for ref in refs)


def test_code_review_bug_investigation_and_release_gate(client: TestClient):
    pm = _login(client, "pm@devflow.ai")
    hdr = {"Authorization": f"Bearer {pm['access_token']}"}
    apex = next(p for p in client.get("/api/v1/projects", headers=hdr).json() if p["key"] == "APEX")

    # Release v2.4.0 must be blocked due to unresolved critical BUG-001
    rels = client.get(f"/api/v1/projects/{apex['id']}/releases", headers=hdr).json()
    assert len(rels) >= 1
    blocked_rel = rels[0]
    pub = client.post(f"/api/v1/projects/{apex['id']}/releases/{blocked_rel['id']}/publish", headers=hdr)
    assert pub.status_code == 400

    # AI Bug Investigator
    bugs = client.get(f"/api/v1/projects/{apex['id']}/bugs", headers=hdr).json()
    inv = client.post(f"/api/v1/projects/{apex['id']}/bugs/{bugs[0]['id']}/investigate", headers=hdr)
    assert inv.status_code == 200
    assert inv.json()["ai_investigation"]["suspected_root_causes"]

    # AI PR Reviewer
    prs = client.get(f"/api/v1/projects/{apex['id']}/pull-requests", headers=hdr).json()
    rev = client.post(f"/api/v1/projects/{apex['id']}/pull-requests/{prs[0]['id']}/ai-review", headers=hdr)
    assert rev.status_code == 200
    assert "disclaimer" in rev.json()["ai_review_summary"]
