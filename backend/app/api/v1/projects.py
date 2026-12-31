"""Project CRUD, team assignment, documents (with RAG indexing), and activity routes."""

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import (
    ActivityLog,
    OrgRole,
    OrganizationMembership,
    Project,
    ProjectDocument,
    ProjectMember,
    Requirement,
    Sprint,
    Task,
    User,
)
from app.services.activity import record_activity
from app.services.rag_service import index_document
from app.services.rbac import get_current_user, require_org_permission, require_project_access

router = APIRouter(prefix="/projects", tags=["Projects"])


class ProjectCreate(BaseModel):
    organization_id: str
    key: str = Field(min_length=2, max_length=12)
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    objectives: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    repo_url: str | None = None
    priority: str = "medium"
    start_date: date | None = None
    target_completion_date: date | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    objectives: list[str] | None = None
    tech_stack: list[str] | None = None
    repo_url: str | None = None
    status: str | None = None
    priority: str | None = None
    is_archived: bool | None = None


class MemberAssign(BaseModel):
    user_id: str
    role: OrgRole = OrgRole.DEVELOPER


class DocCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    doc_type: str = "requirements"
    content: str = Field(min_length=5)


def _serialize_project(db: Session, p: Project) -> dict:
    req_count = db.query(Requirement).filter(Requirement.project_id == p.id).count()
    task_total = db.query(Task).filter(Task.project_id == p.id).count()
    task_done = db.query(Task).filter(Task.project_id == p.id, Task.status == "done").count()
    active_sp = db.query(Sprint).filter(Sprint.project_id == p.id, Sprint.status == "active").first()
    owner = db.query(User).filter(User.id == p.owner_id).first() if p.owner_id else None
    member_count = db.query(ProjectMember).filter(ProjectMember.project_id == p.id).count()
    return {
        "id": p.id,
        "organization_id": p.organization_id,
        "key": p.key,
        "name": p.name,
        "description": p.description,
        "objectives": p.objectives or [],
        "tech_stack": p.tech_stack or [],
        "repo_url": p.repo_url,
        "default_branch": p.default_branch,
        "status": p.status,
        "priority": p.priority,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "target_completion_date": p.target_completion_date.isoformat() if p.target_completion_date else None,
        "owner_name": owner.full_name if owner else None,
        "member_count": member_count,
        "requirements_count": req_count,
        "tasks_total": task_total,
        "tasks_done": task_done,
        "progress_pct": round((task_done / task_total) * 100, 1) if task_total else 0.0,
        "active_sprint_name": active_sp.name if active_sp else None,
        "is_archived": p.is_archived,
        "is_demo": p.is_demo,
        "created_at": p.created_at.isoformat(),
    }


@router.get("")
def list_projects(
    organization_id: str | None = Query(default=None),
    include_archived: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = [
        m.organization_id
        for m in db.query(OrganizationMembership).filter(OrganizationMembership.user_id == user.id).all()
    ]
    if not org_ids:
        return []
    q = db.query(Project).filter(Project.organization_id.in_(org_ids))
    if organization_id:
        q = q.filter(Project.organization_id == organization_id)
    if not include_archived:
        q = q.filter(Project.is_archived.is_(False))
    projects = q.order_by(Project.created_at.desc()).all()
    return [_serialize_project(db, p) for p in projects]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_permission(db, user, payload.organization_id, "project:create")
    key = payload.key.upper().strip()
    if db.query(Project).filter(Project.organization_id == payload.organization_id, Project.key == key).first():
        raise HTTPException(status_code=409, detail=f"Project key '{key}' already exists in this organization.")
    p = Project(
        organization_id=payload.organization_id,
        key=key,
        name=payload.name.strip(),
        description=payload.description,
        objectives=payload.objectives,
        tech_stack=payload.tech_stack,
        repo_url=payload.repo_url,
        priority=payload.priority,
        start_date=payload.start_date,
        target_completion_date=payload.target_completion_date,
        owner_id=user.id,
    )
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.id, user_id=user.id, role=OrgRole.PROJECT_MANAGER))
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="project.created", entity_type="project", entity_id=p.id,
        summary=f"Created project {p.key} — {p.name}",
    )
    db.commit()
    return _serialize_project(db, p)


@router.get("/{project_id}")
def get_project(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, role = require_project_access(db, user, project_id, "project:view")
    data = _serialize_project(db, p)
    data["my_role"] = role.value
    members = db.query(ProjectMember).filter(ProjectMember.project_id == p.id).all()
    data["members"] = []
    for m in members:
        u = db.query(User).filter(User.id == m.user_id).first()
        if u:
            data["members"].append({
                "id": u.id, "full_name": u.full_name, "email": u.email,
                "job_title": u.job_title, "role": m.role.value, "skills": u.skills or [],
                "weekly_capacity_points": u.weekly_capacity_points, "availability_pct": u.availability_pct,
            })
    return data


@router.patch("/{project_id}")
def update_project(project_id: str, payload: ProjectUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "project:edit")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="project.updated", entity_type="project", entity_id=p.id,
        summary=f"Updated project {p.key}",
    )
    db.commit()
    return _serialize_project(db, p)


@router.delete("/{project_id}")
def delete_project(project_id: str, confirm_key: str = Query(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "project:delete")
    if confirm_key.upper() != p.key.upper():
        raise HTTPException(status_code=400, detail=f"Deletion safeguard: pass confirm_key={p.key} to confirm.")
    db.delete(p)
    db.commit()
    return {"message": f"Project {p.key} deleted."}


@router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
def add_project_member(project_id: str, payload: MemberAssign, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "project:edit")
    existing = db.query(ProjectMember).filter(ProjectMember.project_id == p.id, ProjectMember.user_id == payload.user_id).first()
    if existing:
        existing.role = payload.role
    else:
        db.add(ProjectMember(project_id=p.id, user_id=payload.user_id, role=payload.role))
    db.commit()
    return {"message": "Member updated."}


@router.get("/{project_id}/documents")
def list_documents(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    docs = db.query(ProjectDocument).filter(ProjectDocument.project_id == project_id).order_by(ProjectDocument.created_at.desc()).all()
    return [
        {
            "id": d.id, "title": d.title, "doc_type": d.doc_type, "filename": d.filename,
            "indexed_for_rag": d.indexed_for_rag, "content_preview": d.content[:300],
            "created_at": d.created_at.isoformat(),
        }
        for d in docs
    ]


@router.post("/{project_id}/documents", status_code=status.HTTP_201_CREATED)
def create_document(project_id: str, payload: DocCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "req:write")
    doc = ProjectDocument(
        project_id=p.id, title=payload.title, doc_type=payload.doc_type,
        content=payload.content, uploaded_by_id=user.id,
    )
    db.add(doc)
    db.flush()
    chunks = index_document(db, doc)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="document.created", entity_type="document", entity_id=doc.id,
        summary=f"Added document '{doc.title}' ({chunks} RAG chunks indexed)",
    )
    db.commit()
    return {"id": doc.id, "title": doc.title, "chunks_indexed": chunks}


@router.get("/{project_id}/activity")
def get_project_activity(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    rows = db.query(ActivityLog).filter(ActivityLog.project_id == project_id).order_by(ActivityLog.created_at.desc()).limit(50).all()
    return [
        {
            "id": r.id, "actor_name": r.actor_name, "action": r.action,
            "entity_type": r.entity_type, "summary": r.summary, "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
