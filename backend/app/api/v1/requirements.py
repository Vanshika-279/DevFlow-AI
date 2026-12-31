"""Requirements engineering, file upload/extraction, versioning, traceability, and impact analysis routes."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import ProjectDocument, Requirement, RequirementVersion, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_requirement_analyst
from app.services.document_extractor import extract_text_from_upload
from app.services.rag_service import index_document, index_project_artifacts
from app.services.rbac import get_current_user, require_project_access
from app.services.traceability_service import (
    analyze_requirement_change_impact,
    build_traceability_matrix,
)

router = APIRouter(prefix="/projects/{project_id}/requirements", tags=["Requirements"])


class RequirementCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(min_length=5)
    category: str = "functional"
    priority: str = "medium"
    acceptance_criteria: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    implementation_notes: str | None = None


class RequirementUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    priority: str | None = None
    status: str | None = None
    acceptance_criteria: list[str] | None = None
    dependencies: list[str] | None = None
    constraints: list[str] | None = None
    implementation_notes: str | None = None
    change_summary: str = "Updated requirement"


def _serialize_req(r: Requirement) -> dict:
    return {
        "id": r.id,
        "project_id": r.project_id,
        "code": r.code,
        "title": r.title,
        "description": r.description,
        "category": r.category,
        "priority": r.priority,
        "status": r.status,
        "version": r.version,
        "acceptance_criteria": r.acceptance_criteria or [],
        "dependencies": r.dependencies or [],
        "constraints": r.constraints or [],
        "implementation_notes": r.implementation_notes,
        "quality_assessment": r.quality_assessment or {},
        "ambiguities": r.ambiguities or [],
        "conflicts": r.conflicts or [],
        "source_document_id": r.source_document_id,
        "approved_at": r.approved_at.isoformat() if r.approved_at else None,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


@router.get("")
def list_requirements(project_id: str, category: str | None = None, req_status: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    q = db.query(Requirement).filter(Requirement.project_id == project_id)
    if category:
        q = q.filter(Requirement.category == category)
    if req_status:
        q = q.filter(Requirement.status == req_status)
    return [_serialize_req(r) for r in q.order_by(Requirement.code).all()]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_requirement(project_id: str, payload: RequirementCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "req:write")
    count = db.query(Requirement).filter(Requirement.project_id == project_id).count()
    code = f"REQ-{count + 1:03d}"
    while db.query(Requirement).filter(Requirement.project_id == project_id, Requirement.code == code).first():
        count += 1
        code = f"REQ-{count + 1:03d}"

    req = Requirement(
        project_id=project_id,
        code=code,
        title=payload.title.strip(),
        description=payload.description.strip(),
        category=payload.category,
        priority=payload.priority,
        status="draft",
        version=1,
        acceptance_criteria=payload.acceptance_criteria,
        dependencies=payload.dependencies,
        constraints=payload.constraints,
        implementation_notes=payload.implementation_notes,
        created_by_id=user.id,
    )
    db.add(req)
    db.flush()
    db.add(RequirementVersion(
        requirement_id=req.id, version_number=1, title=req.title,
        description=req.description, acceptance_criteria=req.acceptance_criteria,
        change_summary="Initial version", changed_by_id=user.id,
    ))
    index_project_artifacts(db, project_id)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="requirement.created", entity_type="requirement", entity_id=req.id,
        summary=f"Created requirement {req.code}: {req.title}",
    )
    db.commit()
    return _serialize_req(req)


@router.patch("/{req_id}")
def update_requirement(project_id: str, req_id: str, payload: RequirementUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "req:write")
    req = db.query(Requirement).filter(Requirement.id == req_id, Requirement.project_id == project_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found.")

    data = payload.model_dump(exclude_unset=True)
    change_summary = data.pop("change_summary", "Updated requirement")
    substantive = any(k in data for k in ("title", "description", "acceptance_criteria"))
    for k, v in data.items():
        setattr(req, k, v)
    if substantive:
        req.version += 1
        db.add(RequirementVersion(
            requirement_id=req.id, version_number=req.version, title=req.title,
            description=req.description, acceptance_criteria=req.acceptance_criteria or [],
            change_summary=change_summary, changed_by_id=user.id,
        ))
    index_project_artifacts(db, project_id)
    impact = analyze_requirement_change_impact(db, req)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="requirement.updated", entity_type="requirement", entity_id=req.id,
        summary=f"Updated {req.code} to v{req.version} ({change_summary})",
    )
    db.commit()
    out = _serialize_req(req)
    out["change_impact"] = impact
    return out


@router.post("/{req_id}/approve")
def approve_requirement(project_id: str, req_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "req:approve")
    req = db.query(Requirement).filter(Requirement.id == req_id, Requirement.project_id == project_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    req.status = "approved"
    req.approved_by_id = user.id
    req.approved_at = datetime.now(timezone.utc)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="requirement.approved", entity_type="requirement", entity_id=req.id,
        summary=f"Approved requirement {req.code} v{req.version}",
    )
    db.commit()
    return _serialize_req(req)


@router.get("/{req_id}/versions")
def get_requirement_versions(project_id: str, req_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    versions = (
        db.query(RequirementVersion)
        .filter(RequirementVersion.requirement_id == req_id)
        .order_by(RequirementVersion.version_number.desc())
        .all()
    )
    return [
        {
            "version_number": v.version_number, "title": v.title,
            "description": v.description, "acceptance_criteria": v.acceptance_criteria,
            "change_summary": v.change_summary, "created_at": v.created_at.isoformat(),
        }
        for v in versions
    ]


@router.get("/{req_id}/impact")
def get_change_impact(project_id: str, req_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    req = db.query(Requirement).filter(Requirement.id == req_id, Requirement.project_id == project_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    return analyze_requirement_change_impact(db, req)


@router.get("/traceability/matrix")
def get_traceability_matrix(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    return build_traceability_matrix(db, project_id)


@router.post("/upload-document")
async def upload_requirement_document(
    project_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p, _ = require_project_access(db, user, project_id, "req:write")
    content_bytes = await file.read()
    extracted_text = extract_text_from_upload(file.filename or "document.txt", content_bytes)
    doc = ProjectDocument(
        project_id=p.id,
        title=file.filename or "Uploaded Specification",
        doc_type="requirements",
        filename=file.filename,
        mime_type=file.content_type,
        content=extracted_text,
        uploaded_by_id=user.id,
    )
    db.add(doc)
    db.flush()
    chunks = index_document(db, doc)
    analysis = run_requirement_analyst(db, p.id, p.organization_id, {"raw_text": extracted_text})
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="requirement.document_uploaded", entity_type="document", entity_id=doc.id,
        summary=f"Uploaded '{doc.title}' ({chunks} RAG chunks indexed) and analyzed requirements",
    )
    db.commit()
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "extracted_chars": len(extracted_text),
        "chunks_indexed": chunks,
        "analysis": analysis.model_dump(),
    }


@router.post("/audit")
def audit_project_requirements(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    res = run_requirement_analyst(db, p.id, p.organization_id, {})
    db.commit()
    return res.model_dump()
