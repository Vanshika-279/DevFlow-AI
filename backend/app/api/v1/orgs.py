"""Organization, workspace, team membership, and invitation management routes."""

from datetime import datetime, timedelta, timezone
import re
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import generate_secure_token, hash_token
from app.models import (
    OrgRole,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
    Workspace,
)
from app.services.rbac import get_current_user, require_org_permission

router = APIRouter(prefix="/orgs", tags=["Organizations & Teams"])


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = None


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = None


class InviteCreate(BaseModel):
    email: EmailStr
    role: OrgRole = OrgRole.DEVELOPER


class RoleUpdate(BaseModel):
    role: OrgRole


@router.get("")
def list_my_orgs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = db.query(OrganizationMembership).filter(OrganizationMembership.user_id == user.id).all()
    out = []
    for m in memberships:
        org = db.query(Organization).filter(Organization.id == m.organization_id).first()
        if org:
            member_count = db.query(OrganizationMembership).filter(OrganizationMembership.organization_id == org.id).count()
            out.append({
                "id": org.id, "name": org.name, "slug": org.slug, "description": org.description,
                "role": m.role.value, "member_count": member_count, "is_demo": org.is_demo,
            })
    return out


@router.post("", status_code=status.HTTP_201_CREATED)
def create_org(payload: OrgCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-") or "org"
    slug = base
    i = 1
    while db.query(Organization).filter(Organization.slug == slug).first():
        i += 1
        slug = f"{base}-{i}"
    org = Organization(name=payload.name.strip(), slug=slug, description=payload.description)
    db.add(org)
    db.flush()
    db.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrgRole.ORG_ADMIN))
    db.add(Workspace(organization_id=org.id, name="General", slug="general"))
    db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug, "role": OrgRole.ORG_ADMIN.value}


@router.get("/{org_id}/members")
def list_members(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_permission(db, user, org_id, "project:view")
    memberships = db.query(OrganizationMembership).filter(OrganizationMembership.organization_id == org_id).all()
    result = []
    for m in memberships:
        u = db.query(User).filter(User.id == m.user_id).first()
        if u:
            result.append({
                "id": u.id, "email": u.email, "full_name": u.full_name, "job_title": u.job_title,
                "role": m.role.value, "skills": u.skills or [],
                "weekly_capacity_points": u.weekly_capacity_points,
                "availability_pct": u.availability_pct,
                "joined_at": m.joined_at.isoformat(),
            })
    return result


@router.patch("/{org_id}/members/{member_user_id}")
def update_member_role(
    org_id: str,
    member_user_id: str,
    payload: RoleUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_org_permission(db, user, org_id, "org:manage")
    m = (
        db.query(OrganizationMembership)
        .filter(OrganizationMembership.organization_id == org_id, OrganizationMembership.user_id == member_user_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Member not found.")
    m.role = payload.role
    db.commit()
    return {"user_id": member_user_id, "role": m.role.value}


@router.post("/{org_id}/invitations", status_code=status.HTTP_201_CREATED)
def invite_member(
    org_id: str,
    payload: InviteCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_org_permission(db, user, org_id, "org:invite")
    raw_token = generate_secure_token(24)
    inv = OrganizationInvitation(
        organization_id=org_id,
        email=payload.email.lower(),
        role=payload.role,
        token_hash=hash_token(raw_token),
        invited_by_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(inv)
    db.commit()
    return {"id": inv.id, "email": inv.email, "role": inv.role.value, "status": inv.status, "dev_invite_token": raw_token}


@router.get("/{org_id}/invitations")
def list_invitations(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_permission(db, user, org_id, "org:invite")
    invs = db.query(OrganizationInvitation).filter(OrganizationInvitation.organization_id == org_id).order_by(OrganizationInvitation.created_at.desc()).all()
    return [{"id": i.id, "email": i.email, "role": i.role.value, "status": i.status, "expires_at": i.expires_at.isoformat()} for i in invs]


@router.get("/{org_id}/workspaces")
def list_workspaces(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_permission(db, user, org_id, "project:view")
    wss = db.query(Workspace).filter(Workspace.organization_id == org_id).all()
    return [{"id": w.id, "name": w.name, "slug": w.slug, "description": w.description} for w in wss]


@router.post("/{org_id}/workspaces", status_code=status.HTTP_201_CREATED)
def create_workspace(org_id: str, payload: WorkspaceCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_permission(db, user, org_id, "org:manage")
    slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-") or "workspace"
    w = Workspace(organization_id=org_id, name=payload.name.strip(), slug=slug, description=payload.description)
    db.add(w)
    db.commit()
    return {"id": w.id, "name": w.name, "slug": w.slug}
