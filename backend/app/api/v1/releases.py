"""Release management API routes with evidence-based readiness checks and release note generation."""

from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Release, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_release_manager
from app.services.analytics_service import evaluate_release_readiness
from app.services.rbac import get_current_user, require_project_access

router = APIRouter(prefix="/projects/{project_id}/releases", tags=["Releases"])


class ReleaseCreate(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    target_date: date | None = None


def _serialize_release(r: Release) -> dict:
    return {
        "id": r.id, "version": r.version, "name": r.name, "description": r.description,
        "status": r.status, "target_date": r.target_date.isoformat() if r.target_date else None,
        "released_at": r.released_at.isoformat() if r.released_at else None,
        "readiness_score": r.readiness_score, "readiness_report": r.readiness_report or {},
        "release_notes": r.release_notes or "",
        "items": [
            {"id": i.id, "item_type": i.item_type, "title": i.title, "status": i.status}
            for i in r.items
        ],
        "created_at": r.created_at.isoformat(),
    }


@router.get("")
def list_releases(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    rels = db.query(Release).filter(Release.project_id == project_id).order_by(Release.created_at.desc()).all()
    out = []
    for r in rels:
        report = evaluate_release_readiness(db, r)
        r.readiness_score = report["readiness_score"]
        r.readiness_report = report
        out.append(_serialize_release(r))
    db.commit()
    return out


@router.post("", status_code=status.HTTP_201_CREATED)
def create_release(project_id: str, payload: ReleaseCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "release:manage")
    rel = Release(
        project_id=project_id, version=payload.version.strip(),
        name=payload.name.strip(), description=payload.description,
        target_date=payload.target_date, status="planning",
    )
    db.add(rel)
    db.flush()
    report = evaluate_release_readiness(db, rel)
    rel.readiness_score = report["readiness_score"]
    rel.readiness_report = report
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="release.created", entity_type="release", entity_id=rel.id,
        summary=f"Created release {rel.version} ({rel.name})",
    )
    db.commit()
    return _serialize_release(rel)


@router.post("/{release_id}/evaluate-ai")
def evaluate_release_ai(project_id: str, release_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    rel = db.query(Release).filter(Release.id == release_id, Release.project_id == project_id).first()
    if not rel:
        raise HTTPException(status_code=404, detail="Release not found.")
    res = run_release_manager(db, p.id, p.organization_id, {"release_id": rel.id})
    db.commit()
    return {"release": _serialize_release(rel), "agent_result": res.model_dump()}


@router.post("/{release_id}/publish")
def publish_release(project_id: str, release_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "release:manage")
    rel = db.query(Release).filter(Release.id == release_id, Release.project_id == project_id).first()
    if not rel:
        raise HTTPException(status_code=404, detail="Release not found.")
    report = evaluate_release_readiness(db, rel)
    if report["recommended_status"] == "blocked":
        raise HTTPException(
            status_code=400,
            detail=f"Release blocked by quality gates: {report['recommendation']}",
        )
    rel.status = "released"
    rel.released_at = datetime.now(timezone.utc)
    rel.readiness_score = report["readiness_score"]
    rel.readiness_report = report
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="release.published", entity_type="release", entity_id=rel.id,
        summary=f"Published release {rel.version} (score {rel.readiness_score}/100)",
    )
    db.commit()
    return _serialize_release(rel)
