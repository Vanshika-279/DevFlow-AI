"""Bug and defect management API routes with AI Bug Investigator integration."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Bug, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_bug_investigator
from app.services.rag_service import index_project_artifacts
from app.services.rbac import get_current_user, require_project_access

router = APIRouter(prefix="/projects/{project_id}/bugs", tags=["Bugs & Defects"])


class BugCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(min_length=5)
    severity: str = "medium"
    priority: str = "medium"
    affected_component: str | None = None
    error_logs: str | None = None
    steps_to_reproduce: str | None = None
    test_case_id: str | None = None
    task_id: str | None = None
    requirement_id: str | None = None


class BugUpdate(BaseModel):
    status: str | None = None
    severity: str | None = None
    priority: str | None = None
    assignee_id: str | None = None
    root_cause_verified: bool | None = None


def _serialize_bug(b: Bug, users: dict[str, str]) -> dict:
    return {
        "id": b.id, "code": b.code, "title": b.title, "description": b.description,
        "severity": b.severity, "priority": b.priority, "status": b.status,
        "affected_component": b.affected_component, "error_logs": b.error_logs,
        "steps_to_reproduce": b.steps_to_reproduce,
        "test_case_id": b.test_case_id, "task_id": b.task_id, "requirement_id": b.requirement_id,
        "assignee_id": b.assignee_id,
        "assignee_name": users.get(b.assignee_id) if b.assignee_id else None,
        "ai_investigation": b.ai_investigation or {},
        "root_cause_verified": b.root_cause_verified,
        "resolved_at": b.resolved_at.isoformat() if b.resolved_at else None,
        "created_at": b.created_at.isoformat(),
    }


@router.get("")
def list_bugs(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    bugs = db.query(Bug).filter(Bug.project_id == project_id).order_by(Bug.created_at.desc()).all()
    users = {u.id: u.full_name for u in db.query(User).all()}
    return [_serialize_bug(b, users) for b in bugs]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_bug(project_id: str, payload: BugCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "bug:write")
    n = db.query(Bug).filter(Bug.project_id == project_id).count() + 1
    code = f"BUG-{n:03d}"
    while db.query(Bug).filter(Bug.project_id == project_id, Bug.code == code).first():
        n += 1
        code = f"BUG-{n:03d}"
    bug = Bug(
        project_id=project_id, code=code, title=payload.title.strip(),
        description=payload.description.strip(), severity=payload.severity,
        priority=payload.priority, affected_component=payload.affected_component,
        error_logs=payload.error_logs, steps_to_reproduce=payload.steps_to_reproduce,
        test_case_id=payload.test_case_id, task_id=payload.task_id,
        requirement_id=payload.requirement_id, reporter_id=user.id,
    )
    db.add(bug)
    db.flush()
    index_project_artifacts(db, project_id)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="bug.created", entity_type="bug", entity_id=bug.id,
        summary=f"Logged {bug.severity} bug {bug.code}: {bug.title}",
    )
    db.commit()
    return _serialize_bug(bug, {user.id: user.full_name})


@router.patch("/{bug_id}")
def update_bug(project_id: str, bug_id: str, payload: BugUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "bug:write")
    bug = db.query(Bug).filter(Bug.id == bug_id, Bug.project_id == project_id).first()
    if not bug:
        raise HTTPException(status_code=404, detail="Bug not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(bug, k, v)
    if bug.status in {"verified", "closed"} and not bug.resolved_at:
        bug.resolved_at = datetime.now(timezone.utc)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="bug.updated", entity_type="bug", entity_id=bug.id,
        summary=f"Updated {bug.code} status to '{bug.status}'",
    )
    db.commit()
    users = {u.id: u.full_name for u in db.query(User).all()}
    return _serialize_bug(bug, users)


@router.post("/{bug_id}/investigate")
def investigate_bug_ai(project_id: str, bug_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    bug = db.query(Bug).filter(Bug.id == bug_id, Bug.project_id == project_id).first()
    if not bug:
        raise HTTPException(status_code=404, detail="Bug not found.")
    res = run_bug_investigator(db, p.id, p.organization_id, {"bug_id": bug.id})
    bug.ai_investigation = {**res.data, "summary": res.summary, "is_mock": res.is_mock, "model": res.model}
    db.commit()
    users = {u.id: u.full_name for u in db.query(User).all()}
    return _serialize_bug(bug, users)
