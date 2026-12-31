"""Multi-agent AI control center, LangGraph orchestration, HITL approvals, and RAG query routes."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import AgentExecution, AgentMessage, ApprovalRequest, User
from app.services.activity import record_activity
from app.services.agents.orchestrator import (
    WORKFLOW_TEMPLATES,
    apply_approved_request,
    execute_workflow,
)
from app.services.agents.registry import list_agents_payload
from app.services.rag_service import index_project_artifacts, retrieve_context
from app.services.rbac import get_current_user, require_project_access

router = APIRouter(prefix="/ai", tags=["Multi-Agent AI Control Center"])


class OrchestrateRequest(BaseModel):
    project_id: str
    user_request: str = Field(min_length=3, max_length=2000)
    workflow_name: str | None = None
    agents: list[str] | None = None
    context: dict = Field(default_factory=dict)


class ApprovalDecision(BaseModel):
    decision: str  # "approved" | "rejected"
    review_note: str | None = None


class RagSearchRequest(BaseModel):
    project_id: str
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)


@router.get("/status")
def get_ai_status():
    return {
        "active_provider": settings.active_ai_provider,
        "is_mock": settings.is_ai_mock,
        "gemini_configured": bool(settings.GEMINI_API_KEY),
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "model": (
            settings.GEMINI_MODEL
            if settings.active_ai_provider == "gemini"
            else settings.OPENAI_MODEL
            if settings.active_ai_provider == "openai_compatible"
            else "deterministic-heuristic-v1 (MOCK)"
        ),
        "notice": (
            "Running clearly labelled MOCK AI provider. Set GEMINI_API_KEY to enable live Gemini API responses."
            if settings.is_ai_mock
            else f"Connected to live LLM provider: {settings.active_ai_provider}."
        ),
    }


@router.get("/agents")
def list_agents():
    return {
        "agents": list_agents_payload(),
        "workflows": [
            {"id": k, "label": k.replace("_", " ").title(), "agents": v}
            for k, v in WORKFLOW_TEMPLATES.items()
        ],
    }


@router.post("/orchestrate", status_code=status.HTTP_201_CREATED)
def run_orchestrator(payload: OrchestrateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project, _ = require_project_access(db, user, payload.project_id, "ai:run")
    execution = execute_workflow(
        db,
        project=project,
        user=user,
        user_request=payload.user_request,
        workflow_name=payload.workflow_name,
        explicit_agents=payload.agents,
        context=payload.context,
    )
    db.commit()
    return _serialize_execution(db, execution, include_messages=True)


@router.get("/executions")
def list_executions(project_id: str = Query(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    rows = (
        db.query(AgentExecution)
        .filter(AgentExecution.project_id == project_id)
        .order_by(AgentExecution.created_at.desc())
        .limit(30)
        .all()
    )
    return [_serialize_execution(db, r, include_messages=False) for r in rows]


@router.get("/executions/{execution_id}")
def get_execution(execution_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ex = db.query(AgentExecution).filter(AgentExecution.id == execution_id).first()
    if not ex:
        raise HTTPException(status_code=404, detail="Execution not found.")
    require_project_access(db, user, ex.project_id, "project:view")
    return _serialize_execution(db, ex, include_messages=True)


@router.get("/approvals")
def list_approvals(project_id: str = Query(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    rows = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.project_id == project_id)
        .order_by(ApprovalRequest.created_at.desc())
        .all()
    )
    return [
        {
            "id": a.id, "execution_id": a.execution_id, "project_id": a.project_id,
            "agent_name": a.agent_name, "action_type": a.action_type,
            "title": a.title, "description": a.description,
            "proposed_changes": a.proposed_changes, "status": a.status,
            "review_note": a.review_note,
            "created_at": a.created_at.isoformat(),
            "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
        }
        for a in rows
    ]


@router.post("/approvals/{approval_id}/decide")
def decide_approval(approval_id: str, payload: ApprovalDecision, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    approval = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).first()
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    p, _ = require_project_access(db, user, approval.project_id, "ai:approve")
    if approval.status != "pending":
        raise HTTPException(status_code=400, detail=f"Approval already '{approval.status}'.")
    if payload.decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Decision must be 'approved' or 'rejected'.")

    approval.status = payload.decision
    approval.reviewed_by_id = user.id
    approval.review_note = payload.review_note
    approval.reviewed_at = datetime.now(timezone.utc)

    applied = {}
    if payload.decision == "approved":
        applied = apply_approved_request(db, approval, user)

    # Update parent execution status if no pending approvals remain
    remaining = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.execution_id == approval.execution_id, ApprovalRequest.status == "pending")
        .count()
    )
    if remaining == 0:
        ex = db.query(AgentExecution).filter(AgentExecution.id == approval.execution_id).first()
        if ex:
            ex.status = "completed"

    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action=f"ai.approval_{payload.decision}", entity_type="approval_request", entity_id=approval.id,
        summary=f"{payload.decision.capitalize()} AI proposal '{approval.title}'",
    )
    db.commit()
    return {"id": approval.id, "status": approval.status, "applied": applied}


@router.post("/rag/search")
def rag_search(payload: RagSearchRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, payload.project_id, "project:view")
    hits = retrieve_context(db, payload.project_id, payload.query, top_k=payload.top_k)
    db.commit()
    return {"project_id": payload.project_id, "query": payload.query, "results": hits}


@router.post("/rag/reindex/{project_id}")
def rag_reindex(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "ai:run")
    count = index_project_artifacts(db, project_id)
    db.commit()
    return {"project_id": project_id, "indexed_artifacts": count}


def _serialize_execution(db: Session, ex: AgentExecution, include_messages: bool) -> dict:
    data = {
        "id": ex.id, "project_id": ex.project_id, "workflow_name": ex.workflow_name,
        "user_request": ex.user_request, "agents_invoked": ex.agents_invoked or [],
        "status": ex.status, "provider_used": ex.provider_used, "is_mock": ex.is_mock,
        "model_name": ex.model_name, "consolidated_result": ex.consolidated_result or {},
        "execution_trace": ex.execution_trace or [], "error_message": ex.error_message,
        "duration_ms": ex.duration_ms, "created_at": ex.created_at.isoformat(),
        "completed_at": ex.completed_at.isoformat() if ex.completed_at else None,
    }
    if include_messages:
        msgs = (
            db.query(AgentMessage)
            .filter(AgentMessage.execution_id == ex.id)
            .order_by(AgentMessage.timestamp)
            .all()
        )
        data["messages"] = [
            {
                "id": m.id, "execution_id": m.execution_id, "project_id": m.project_id,
                "source_agent": m.source_agent, "target_agent": m.target_agent,
                "message_type": m.message_type, "related_artifact_id": m.related_artifact_id,
                "payload": m.payload, "timestamp": m.timestamp.isoformat(),
            }
            for m in msgs
        ]
    return data
