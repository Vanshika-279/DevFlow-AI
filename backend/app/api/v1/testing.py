"""Testing & QA API routes: test suites, test cases, test runs, and AI test generation."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import TestCase, TestResult, TestRun, TestSuite, User
from app.services.activity import record_activity
from app.services.agents.implementations import run_test_engineer
from app.services.rbac import get_current_user, require_project_access
from app.services.traceability_service import ensure_link

router = APIRouter(prefix="/projects/{project_id}/testing", tags=["Testing & QA"])


class TestCaseCreate(BaseModel):
    suite_id: str | None = None
    requirement_id: str | None = None
    story_id: str | None = None
    title: str = Field(min_length=3, max_length=240)
    test_type: str = "functional"
    priority: str = "medium"
    steps: list[str] = Field(default_factory=list)
    expected_result: str
    automated_code: str | None = None


class TestCaseStatusUpdate(BaseModel):
    status: str  # passed | failed | blocked | skipped | not_run


class RunCreate(BaseModel):
    name: str
    environment: str = "staging"
    results: list[dict]  # [{test_case_id, status, notes?}]


@router.get("/overview")
def get_testing_overview(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    suites = db.query(TestSuite).filter(TestSuite.project_id == project_id).all()
    cases = db.query(TestCase).filter(TestCase.project_id == project_id).order_by(TestCase.code).all()
    runs = db.query(TestRun).filter(TestRun.project_id == project_id).order_by(TestRun.executed_at.desc()).limit(10).all()
    executed = [c for c in cases if c.last_status in {"passed", "failed", "blocked"}]
    passed = sum(1 for c in executed if c.last_status == "passed")
    return {
        "summary": {
            "total_cases": len(cases),
            "passed": sum(1 for c in cases if c.last_status == "passed"),
            "failed": sum(1 for c in cases if c.last_status == "failed"),
            "blocked": sum(1 for c in cases if c.last_status == "blocked"),
            "not_run": sum(1 for c in cases if c.last_status == "not_run"),
            "pass_rate_pct": round((passed / len(executed)) * 100, 1) if executed else 0.0,
        },
        "suites": [{"id": s.id, "name": s.name, "description": s.description, "suite_type": s.suite_type} for s in suites],
        "cases": [
            {
                "id": c.id, "code": c.code, "suite_id": c.suite_id,
                "requirement_id": c.requirement_id, "story_id": c.story_id,
                "title": c.title, "test_type": c.test_type, "priority": c.priority,
                "steps": c.steps or [], "expected_result": c.expected_result,
                "automated_code": c.automated_code, "last_status": c.last_status,
            }
            for c in cases
        ],
        "runs": [
            {
                "id": r.id, "name": r.name, "environment": r.environment,
                "total_cases": r.total_cases, "passed_cases": r.passed_cases,
                "failed_cases": r.failed_cases, "blocked_cases": r.blocked_cases,
                "executed_at": r.executed_at.isoformat(),
            }
            for r in runs
        ],
    }


@router.post("/cases", status_code=status.HTTP_201_CREATED)
def create_test_case(project_id: str, payload: TestCaseCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "test:write")
    n = db.query(TestCase).filter(TestCase.project_id == project_id).count() + 1
    code = f"TC-{n:03d}"
    while db.query(TestCase).filter(TestCase.project_id == project_id, TestCase.code == code).first():
        n += 1
        code = f"TC-{n:03d}"
    tc = TestCase(
        project_id=project_id, suite_id=payload.suite_id,
        requirement_id=payload.requirement_id, story_id=payload.story_id,
        code=code, title=payload.title, test_type=payload.test_type,
        priority=payload.priority, steps=payload.steps,
        expected_result=payload.expected_result, automated_code=payload.automated_code,
    )
    db.add(tc)
    db.flush()
    if tc.requirement_id:
        ensure_link(db, project_id, "requirement", tc.requirement_id, "test_case", tc.id, "verified_by")
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="test_case.created", entity_type="test_case", entity_id=tc.id,
        summary=f"Created test case {tc.code}: {tc.title}",
    )
    db.commit()
    return {"id": tc.id, "code": tc.code, "title": tc.title}


@router.patch("/cases/{case_id}/status")
def update_case_status(project_id: str, case_id: str, payload: TestCaseStatusUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "test:run")
    tc = db.query(TestCase).filter(TestCase.id == case_id, TestCase.project_id == project_id).first()
    if not tc:
        raise HTTPException(status_code=404, detail="Test case not found.")
    tc.last_status = payload.status
    db.commit()
    return {"id": tc.id, "code": tc.code, "last_status": tc.last_status}


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def execute_test_run(project_id: str, payload: RunCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "test:run")
    passed = sum(1 for r in payload.results if r.get("status") == "passed")
    failed = sum(1 for r in payload.results if r.get("status") == "failed")
    blocked = sum(1 for r in payload.results if r.get("status") == "blocked")
    tr = TestRun(
        project_id=project_id, name=payload.name, environment=payload.environment,
        status="completed", total_cases=len(payload.results),
        passed_cases=passed, failed_cases=failed, blocked_cases=blocked,
        executed_by_id=user.id,
    )
    db.add(tr)
    db.flush()
    for item in payload.results:
        tc_id = item.get("test_case_id")
        st = item.get("status", "passed")
        db.add(TestResult(test_run_id=tr.id, test_case_id=tc_id, status=st, notes=item.get("notes")))
        tc = db.query(TestCase).filter(TestCase.id == tc_id, TestCase.project_id == project_id).first()
        if tc:
            tc.last_status = st
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="test_run.executed", entity_type="test_run", entity_id=tr.id,
        summary=f"Executed test run '{tr.name}' ({passed} passed, {failed} failed)",
    )
    db.commit()
    return {"id": tr.id, "passed": passed, "failed": failed, "blocked": blocked}


@router.post("/generate-ai")
def generate_tests_ai(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    res = run_test_engineer(db, p.id, p.organization_id, {})
    return res.model_dump()
