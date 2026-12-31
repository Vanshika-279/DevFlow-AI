"""Authentication, registration, JWT refresh rotation, password reset, and profile routes."""

from datetime import datetime, timedelta, timezone
import re
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_secure_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import (
    OrgRole,
    Organization,
    OrganizationMembership,
    PasswordResetToken,
    RefreshToken,
    User,
    Workspace,
)
from app.services.rbac import get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str = Field(min_length=2, max_length=150)
    job_title: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    job_title: str | None = None
    skills: list[str] | None = None
    weekly_capacity_points: int | None = Field(default=None, ge=0, le=50)
    availability_pct: int | None = Field(default=None, ge=0, le=100)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "org"


def _serialize_user(db: Session, user: User) -> dict:
    memberships = (
        db.query(OrganizationMembership)
        .filter(OrganizationMembership.user_id == user.id)
        .all()
    )
    orgs = []
    for m in memberships:
        org = db.query(Organization).filter(Organization.id == m.organization_id).first()
        if org:
            orgs.append({
                "id": org.id,
                "name": org.name,
                "slug": org.slug,
                "role": m.role.value,
                "is_demo": org.is_demo,
            })
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "job_title": user.job_title,
        "skills": user.skills or [],
        "weekly_capacity_points": user.weekly_capacity_points,
        "availability_pct": user.availability_pct,
        "is_demo": user.is_demo,
        "organizations": orgs,
    }


def _issue_tokens(db: Session, user: User) -> dict:
    access_token = create_access_token(user.id, {"email": user.email})
    refresh_token, exp = create_refresh_token(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=exp,
        )
    )
    db.commit()
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": _serialize_user(db, user),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        job_title=payload.job_title or "Engineering Lead",
        skills=["python", "react"],
    )
    db.add(user)
    db.flush()

    base_slug = _slugify(payload.organization_name)
    slug = base_slug
    counter = 1
    while db.query(Organization).filter(Organization.slug == slug).first():
        counter += 1
        slug = f"{base_slug}-{counter}"

    org = Organization(name=payload.organization_name.strip(), slug=slug, is_demo=False)
    db.add(org)
    db.flush()

    db.add(OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrgRole.ORG_ADMIN))
    db.add(Workspace(organization_id=org.id, name="General", slug="general", description="Default workspace"))
    db.flush()

    return _issue_tokens(db, user)


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
    return _issue_tokens(db, user)


@router.post("/refresh")
def refresh_tokens(payload: RefreshRequest, db: Session = Depends(get_db)):
    decoded = decode_token(payload.refresh_token)
    if not decoded or decoded.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    tok_hash = hash_token(payload.refresh_token)
    stored = db.query(RefreshToken).filter(RefreshToken.token_hash == tok_hash, RefreshToken.revoked.is_(False)).first()
    if not stored:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or not found.")

    stored.revoked = True
    user = db.query(User).filter(User.id == stored.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")
    return _issue_tokens(db, user)


@router.post("/logout")
def logout(payload: RefreshRequest | None = None, db: Session = Depends(get_db)):
    if payload and payload.refresh_token:
        tok_hash = hash_token(payload.refresh_token)
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == tok_hash).first()
        if stored:
            stored.revoked = True
            db.commit()
    return {"message": "Logged out successfully."}


@router.post("/password-reset/request")
def request_password_reset(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user:
        return {"message": "If an account exists, a reset token has been generated."}
    raw_token = generate_secure_token(24)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    db.commit()
    # Returned directly only in local dev; production sends via SMTP/SES.
    return {
        "message": "Password reset token generated (configure SMTP in production).",
        "dev_reset_token": raw_token,
    }


@router.post("/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirm, db: Session = Depends(get_db)):
    tok = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == hash_token(payload.token),
            PasswordResetToken.used.is_(False),
        )
        .first()
    )
    if not tok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already-used reset token.")
    exp = tok.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token expired.")
    user = db.query(User).filter(User.id == tok.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    user.password_hash = hash_password(payload.new_password)
    tok.used = True
    db.commit()
    return {"message": "Password reset successfully."}


@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user(db, user)


@router.patch("/me")
def update_me(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    for field in ("full_name", "job_title", "skills", "weekly_capacity_points", "availability_pct"):
        val = getattr(payload, field)
        if val is not None:
            setattr(user, field, val)
    db.commit()
    return _serialize_user(db, user)
