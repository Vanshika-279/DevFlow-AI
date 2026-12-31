"""Activity logging, notification creation, and real-time WebSocket event dispatch."""

from sqlalchemy.orm import Session

from app.core.ws import ws_manager
from app.models import ActivityLog, Notification, User


def record_activity(
    db: Session,
    *,
    organization_id: str,
    action: str,
    entity_type: str,
    summary: str,
    project_id: str | None = None,
    entity_id: str | None = None,
    actor: User | None = None,
    actor_name: str | None = None,
    metadata: dict | None = None,
) -> ActivityLog:
    entry = ActivityLog(
        organization_id=organization_id,
        project_id=project_id,
        actor_id=actor.id if actor else None,
        actor_name=actor_name or (actor.full_name if actor else "System"),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        metadata_json=metadata or {},
    )
    db.add(entry)
    db.flush()

    if project_id:
        ws_manager.broadcast_sync(
            f"project:{project_id}",
            "activity.created",
            {
                "id": entry.id,
                "action": action,
                "entity_type": entity_type,
                "summary": summary,
                "actor_name": entry.actor_name,
                "created_at": entry.created_at.isoformat(),
            },
        )
    return entry


def create_notification(
    db: Session,
    *,
    organization_id: str,
    title: str,
    message: str,
    severity: str = "info",
    project_id: str | None = None,
    user_id: str | None = None,
    link: str | None = None,
) -> Notification:
    notif = Notification(
        organization_id=organization_id,
        project_id=project_id,
        user_id=user_id,
        title=title,
        message=message,
        severity=severity,
        link=link,
    )
    db.add(notif)
    db.flush()

    ws_manager.broadcast_sync(
        f"org:{organization_id}",
        "notification.created",
        {
            "id": notif.id,
            "title": title,
            "message": message,
            "severity": severity,
            "link": link,
        },
    )
    return notif
