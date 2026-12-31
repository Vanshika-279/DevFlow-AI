"""Development, pull request management, and AI code review routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import PullRequest, ReviewComment, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_code_reviewer
from app.services.rbac import get_current_user, require_project_access

router = APIRouter(prefix="/projects/{project_id}/pull-requests", tags=["Code Review"])


class PRCreate(BaseModel):
    task_id: str | None = None
    title: str = Field(min_length=3, max_length=240)
    description: str | None = None
    source_branch: str
    target_branch: str = "main"
    diff_content: str = ""
    files_changed: list[str] = Field(default_factory=list)


class CommentCreate(BaseModel):
    body: str = Field(min_length=2)
    file_path: str | None = None
    line_number: int | None = None


class PRStatusUpdate(BaseModel):
    status: str  # open | approved | changes_requested | merged | closed


def _serialize_pr(db: Session, pr: PullRequest) -> dict:
    author = db.query(User).filter(User.id == pr.author_id).first() if pr.author_id else None
    return {
        "id": pr.id, "project_id": pr.project_id, "task_id": pr.task_id,
        "number": pr.number, "title": pr.title, "description": pr.description,
        "author_name": author.full_name if author else "Unknown",
        "source_branch": pr.source_branch, "target_branch": pr.target_branch,
        "status": pr.status, "diff_content": pr.diff_content,
        "files_changed": pr.files_changed or [], "additions": pr.additions, "deletions": pr.deletions,
        "ai_review_summary": pr.ai_review_summary or {},
        "comments": [
            {
                "id": c.id, "author_label": c.author_label, "is_ai": c.is_ai,
                "finding_type": c.finding_type, "severity": c.severity,
                "file_path": c.file_path, "line_number": c.line_number,
                "body": c.body, "resolved": c.resolved, "created_at": c.created_at.isoformat(),
            }
            for c in pr.comments
        ],
        "created_at": pr.created_at.isoformat(),
    }


@router.get("")
def list_prs(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    prs = db.query(PullRequest).filter(PullRequest.project_id == project_id).order_by(PullRequest.number.desc()).all()
    return [_serialize_pr(db, pr) for pr in prs]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_pr(project_id: str, payload: PRCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "pr:write")
    last = db.query(PullRequest).filter(PullRequest.project_id == project_id).order_by(PullRequest.number.desc()).first()
    num = (last.number + 1) if last else 1
    additions = sum(1 for ln in payload.diff_content.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    deletions = sum(1 for ln in payload.diff_content.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    pr = PullRequest(
        project_id=project_id, task_id=payload.task_id, number=num,
        title=payload.title, description=payload.description,
        author_id=user.id, source_branch=payload.source_branch,
        target_branch=payload.target_branch, diff_content=payload.diff_content,
        files_changed=payload.files_changed, additions=additions, deletions=deletions,
    )
    db.add(pr)
    db.flush()
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="pr.created", entity_type="pull_request", entity_id=pr.id,
        summary=f"Opened PR #{pr.number}: {pr.title}",
    )
    db.commit()
    return _serialize_pr(db, pr)


@router.post("/{pr_id}/ai-review")
def trigger_ai_review(project_id: str, pr_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    pr = db.query(PullRequest).filter(PullRequest.id == pr_id, PullRequest.project_id == project_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Pull request not found.")
    res = run_code_reviewer(db, p.id, p.organization_id, {"pr_id": pr.id})
    findings = res.data.get("findings", [])
    for f in findings:
        db.add(ReviewComment(
            pull_request_id=pr.id, author_label="Code Reviewer Agent (AI)",
            is_ai=True, finding_type=f["finding_type"], severity=f["severity"],
            line_number=f.get("line"), body=f["message"],
        ))
    pr.ai_review_summary = {
        "confirmed_issues": sum(1 for f in findings if f["finding_type"] == "confirmed_issue"),
        "potential_concerns": sum(1 for f in findings if f["finding_type"] == "potential_concern"),
        "reviewed_by": f"Code Reviewer Agent ({'Mock' if res.is_mock else res.provider})",
        "disclaimer": res.data.get("disclaimer"),
    }
    db.commit()
    return _serialize_pr(db, pr)


@router.post("/{pr_id}/comments", status_code=status.HTTP_201_CREATED)
def add_comment(project_id: str, pr_id: str, payload: CommentCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "pr:review")
    pr = db.query(PullRequest).filter(PullRequest.id == pr_id, PullRequest.project_id == project_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Pull request not found.")
    c = ReviewComment(
        pull_request_id=pr.id, author_id=user.id, author_label=user.full_name,
        is_ai=False, finding_type="comment", severity="info",
        file_path=payload.file_path, line_number=payload.line_number, body=payload.body,
    )
    db.add(c)
    db.commit()
    return {"id": c.id, "body": c.body}


@router.patch("/{pr_id}/status")
def update_pr_status(project_id: str, pr_id: str, payload: PRStatusUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "pr:review")
    pr = db.query(PullRequest).filter(PullRequest.id == pr_id, PullRequest.project_id == project_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Pull request not found.")
    pr.status = payload.status
    db.commit()
    return {"id": pr.id, "status": pr.status}
