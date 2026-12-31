"""Dashboard metrics, notifications, activity feed, and settings/integrations API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import (
    ActivityLog,
    IntegrationSetting,
    Notification,
    OrganizationMembership,
    User,
)
from app.services.analytics_service import compute_dashboard_metrics
from app.services.rbac import get_current_user, require_org_permission

router = APIRouter(tags=["Dashboard, Notifications & Settings"])


class IntegrationUpdate(BaseModel):
    enabled: bool
    config: dict = {}


def _resolve_org_id(db: Session, user: User, org_id: str | None) -> str:
    if org_id:
        m = db.query(OrganizationMembership).filter(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == org_id,
        ).first()
        if not m:
            raise HTTPException(status_code=403, detail="Not a member of this organization.")
        return org_id
    first = db.query(OrganizationMembership).filter(OrganizationMembership.user_id == user.id).first()
    if not first:
        raise HTTPException(status_code=404, detail="User does not belong to any organization.")
    return first.organization_id


@router.get("/dashboard/metrics")
def get_dashboard_metrics(
    organization_id: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    return compute_dashboard_metrics(db, org_id, project_id=project_id)


@router.get("/notifications")
def list_notifications(
    organization_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    rows = (
        db.query(Notification)
        .filter(Notification.organization_id == org_id)
        .order_by(Notification.created_at.desc())
        .limit(40)
        .all()
    )
    return {
        "unread_count": sum(1 for n in rows if not n.is_read),
        "items": [
            {
                "id": n.id, "title": n.title, "message": n.message,
                "severity": n.severity, "link": n.link, "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ],
    }


@router.post("/notifications/{notif_id}/read")
def mark_notification_read(notif_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter(Notification.id == notif_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    organization_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    db.query(Notification).filter(Notification.organization_id == org_id, Notification.is_read.is_(False)).update({"is_read": True})
    db.commit()
    return {"message": "All notifications marked as read."}


@router.get("/activity")
def list_org_activity(
    organization_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    rows = db.query(ActivityLog).filter(ActivityLog.organization_id == org_id).order_by(ActivityLog.created_at.desc()).limit(50).all()
    return [
        {
            "id": a.id, "actor_name": a.actor_name, "action": a.action,
            "entity_type": a.entity_type, "summary": a.summary,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/settings/integrations")
def list_integrations(
    organization_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    rows = db.query(IntegrationSetting).filter(IntegrationSetting.organization_id == org_id).all()
    return {
        "ai_provider": settings.active_ai_provider,
        "is_ai_mock": settings.is_ai_mock,
        "database_dialect": "sqlite" if settings.is_sqlite else "postgresql",
        "celery_enabled": settings.USE_CELERY,
        "integrations": [
            {
                "id": r.id, "provider": r.provider, "enabled": r.enabled,
                "config": r.config or {}, "updated_at": r.updated_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.put("/settings/integrations/{provider}")
def update_integration(
    provider: str,
    payload: IntegrationUpdate,
    organization_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org_id(db, user, organization_id)
    require_org_permission(db, user, org_id, "settings:manage")
    row = (
        db.query(IntegrationSetting)
        .filter(IntegrationSetting.organization_id == org_id, IntegrationSetting.provider == provider)
        .first()
    )
    if not row:
        row = IntegrationSetting(organization_id=org_id, provider=provider, enabled=payload.enabled, config=payload.config)
        db.add(row)
    else:
        row.enabled = payload.enabled
        row.config = payload.config
    db.commit()
    return {"provider": row.provider, "enabled": row.enabled, "config": row.config}
