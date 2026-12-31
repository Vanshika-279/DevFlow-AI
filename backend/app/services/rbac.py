"""Strict backend Role-Based Access Control (RBAC) and project-scoping dependencies."""

from typing import Iterable
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models import (
    OrgRole,
    OrganizationMembership,
    Project,
    ProjectMember,
    User,
)

bearer_scheme = HTTPBearer(auto_error=False)


# Permission matrix per role
ROLE_PERMISSIONS: dict[OrgRole, set[str]] = {
    OrgRole.ORG_ADMIN: {
        "org:manage",
        "org:invite",
        "project:create",
        "project:edit",
        "project:delete",
        "project:view",
        "req:write",
        "req:approve",
        "sprint:manage",
        "task:write",
        "task:move",
        "pr:write",
        "pr:review",
        "test:write",
        "test:run",
        "bug:write",
        "cicd:manage",
        "release:manage",
        "ai:run",
        "ai:approve",
        "settings:manage",
    },
    OrgRole.PROJECT_MANAGER: {
        "org:invite",
        "project:create",
        "project:edit",
        "project:view",
        "req:write",
        "req:approve",
        "sprint:manage",
        "task:write",
        "task:move",
        "pr:review",
        "bug:write",
        "release:manage",
        "ai:run",
        "ai:approve",
    },
    OrgRole.SCRUM_MASTER: {
        "project:view",
        "sprint:manage",
        "task:write",
        "task:move",
        "bug:write",
        "ai:run",
        "ai:approve",
    },
    OrgRole.DEVELOPER: {
        "project:view",
        "task:write",
        "task:move",
        "pr:write",
        "pr:review",
        "bug:write",
        "ai:run",
    },
    OrgRole.QA_ENGINEER: {
        "project:view",
        "test:write",
        "test:run",
        "bug:write",
        "task:move",
        "ai:run",
    },
    OrgRole.VIEWER: {
        "project:view",
    },
}


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(credentials.credentials)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
        )
    return user


def get_user_org_membership(
    db: Session, user_id: str, organization_id: str
) -> OrganizationMembership | None:
    return (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == organization_id,
        )
        .first()
    )


def get_effective_role(
    db: Session, user: User, project: Project
) -> OrgRole | None:
    org_membership = get_user_org_membership(db, user.id, project.organization_id)
    if not org_membership:
        return None
    if org_membership.role == OrgRole.ORG_ADMIN:
        return OrgRole.ORG_ADMIN
    proj_membership = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project.id, ProjectMember.user_id == user.id)
        .first()
    )
    if proj_membership:
        return proj_membership.role
    return org_membership.role


def has_permission(role: OrgRole | None, permission: str) -> bool:
    if role is None:
        return False
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_org_permission(
    db: Session, user: User, organization_id: str, permission: str
) -> OrganizationMembership:
    membership = get_user_org_membership(db, user.id, organization_id)
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization.",
        )
    if not has_permission(membership.role, permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{membership.role.value}' lacks permission '{permission}'.",
        )
    return membership


def require_project_access(
    db: Session,
    user: User,
    project_id: str,
    permission: str = "project:view",
) -> tuple[Project, OrgRole]:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    role = get_effective_role(db, user, project)
    if not has_permission(role, permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Insufficient permissions ('{permission}') for project {project.key}.",
        )
    return project, role  # type: ignore[return-value]


def require_any_org_role(
    db: Session, user: User, organization_id: str, allowed_roles: Iterable[OrgRole]
) -> OrganizationMembership:
    membership = get_user_org_membership(db, user.id, organization_id)
    if not membership or membership.role not in set(allowed_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have the required organization role for this action.",
        )
    return membership
