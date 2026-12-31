"""CI/CD pipeline monitoring, trigger, and AI failure analysis API routes."""

from datetime import datetime, timezone
import secrets
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import PipelineJob, PipelineRun, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_cicd_analyst
from app.services.rbac import get_current_user, require_project_access

router = APIRouter(prefix="/projects/{project_id}/pipelines", tags=["CI/CD Pipelines"])


class PipelineTrigger(BaseModel):
    branch: str = "main"
    environment: str = "staging"
    commit_message: str = "Manual CI/CD verification run"
    simulate_status: str = "success"  # success | failed


def _serialize_run(r: PipelineRun) -> dict:
    return {
        "id": r.id, "pipeline_name": r.pipeline_name, "branch": r.branch,
        "commit_sha": r.commit_sha, "commit_message": r.commit_message,
        "status": r.status, "environment": r.environment, "trigger": r.trigger,
        "duration_seconds": r.duration_seconds, "ai_analysis": r.ai_analysis or {},
        "started_at": r.started_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "jobs": [
            {
                "id": j.id, "stage_name": j.stage_name, "status": j.status,
                "duration_seconds": j.duration_seconds, "log_excerpt": j.log_excerpt,
            }
            for j in r.jobs
        ],
    }


@router.get("")
def list_pipelines(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    runs = db.query(PipelineRun).filter(PipelineRun.project_id == project_id).order_by(PipelineRun.started_at.desc()).limit(25).all()
    return [_serialize_run(r) for r in runs]


@router.post("/trigger", status_code=status.HTTP_201_CREATED)
def trigger_pipeline(project_id: str, payload: PipelineTrigger, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "cicd:manage")
    now = datetime.now(timezone.utc)
    final_status = "failed" if payload.simulate_status == "failed" else "success"
    run = PipelineRun(
        project_id=project_id, pipeline_name=f"{p.key} CI/CD",
        branch=payload.branch, commit_sha=secrets.token_hex(20),
        commit_message=payload.commit_message, status=final_status,
        environment=payload.environment, trigger="manual",
        duration_seconds=184 if final_status == "success" else 112,
        started_at=now, finished_at=now,
    )
    db.add(run)
    db.flush()
    stages = [
        ("Lint & Typecheck", "success", 24, "ruff + tsc clean."),
        ("Unit & Integration Tests", final_status, 88, "pytest: all green." if final_status == "success" else "FAILED: assertion error in integration test suite."),
        ("Docker Build & Security Scan", "success" if final_status == "success" else "cancelled", 48, "Image scanned cleanly." if final_status == "success" else "Skipped."),
        ("Deploy", "success" if final_status == "success" else "cancelled", 24, f"Deployed to {payload.environment}." if final_status == "success" else "Skipped."),
    ]
    for name, st, dur, log in stages:
        db.add(PipelineJob(pipeline_run_id=run.id, stage_name=name, status=st, duration_seconds=dur, log_excerpt=log))
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="pipeline.triggered", entity_type="pipeline_run", entity_id=run.id,
        summary=f"Triggered pipeline on '{run.branch}' ({run.status})",
    )
    db.commit()
    return _serialize_run(run)


@router.post("/analyze-ai")
def analyze_pipelines_ai(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    res = run_cicd_analyst(db, p.id, p.organization_id, {})
    return res.model_dump()
