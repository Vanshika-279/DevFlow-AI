"""Agile & Scrum API routes: user stories, sprints, Scrum board tasks, dependencies, analytics, retrospectives."""

from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.ws import ws_manager
from app.models import (
    Retrospective,
    Sprint,
    SprintSnapshot,
    Task,
    TaskDependency,
    User,
    UserStory,
)
from app.services.activity import record_activity
from app.services.agents.implementations import run_retrospective_analyst
from app.services.rbac import get_current_user, require_project_access
from app.services.traceability_service import ensure_link

router = APIRouter(prefix="/projects/{project_id}/agile", tags=["Agile & Scrum"])

VALID_TASK_STATUSES = {"backlog", "todo", "in_progress", "in_review", "testing", "done", "blocked"}
# Backend-validated status transition graph (allows flexible Scrum flow while preventing invalid values)
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "backlog": {"todo", "in_progress", "blocked", "backlog"},
    "todo": {"backlog", "in_progress", "blocked", "todo"},
    "in_progress": {"todo", "in_review", "testing", "blocked", "done", "in_progress"},
    "in_review": {"in_progress", "testing", "done", "blocked", "in_review"},
    "testing": {"in_progress", "in_review", "done", "blocked", "testing"},
    "blocked": {"todo", "in_progress", "in_review", "testing", "backlog", "blocked"},
    "done": {"in_progress", "testing", "in_review", "done"},
}


class StoryCreate(BaseModel):
    requirement_id: str | None = None
    title: str = Field(min_length=3, max_length=240)
    as_a: str = "user"
    i_want: str = Field(min_length=3)
    so_that: str = Field(min_length=3)
    business_value: int = Field(default=60, ge=0, le=100)
    story_points: int = Field(default=3, ge=1, le=34)
    priority: str = "medium"
    acceptance_criteria: list[str] = Field(default_factory=list)


class SprintCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    goal: str | None = None
    start_date: date
    end_date: date
    duration_days: int = Field(default=14, ge=1, le=60)
    capacity_points: int = Field(default=30, ge=1, le=200)


class TaskCreate(BaseModel):
    sprint_id: str | None = None
    story_id: str | None = None
    title: str = Field(min_length=3, max_length=240)
    description: str | None = None
    priority: str = "medium"
    story_points: int = Field(default=2, ge=1, le=21)
    estimated_hours: float = 4.0
    assignee_id: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    due_date: date | None = None
    branch_name: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    sprint_id: str | None = None
    status: str | None = None
    priority: str | None = None
    story_points: int | None = None
    assignee_id: str | None = None
    branch_name: str | None = None
    blocker_reason: str | None = None
    position: int | None = None


class TaskMove(BaseModel):
    status: str
    position: int = 0
    blocker_reason: str | None = None


class DependencyCreate(BaseModel):
    depends_on_task_id: str


@router.get("/stories")
def list_stories(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    stories = db.query(UserStory).filter(UserStory.project_id == project_id).order_by(UserStory.code).all()
    users = {u.id: u.full_name for u in db.query(User).all()}
    return [
        {
            "id": s.id, "code": s.code, "requirement_id": s.requirement_id,
            "title": s.title, "description": s.description,
            "as_a": s.as_a, "i_want": s.i_want, "so_that": s.so_that,
            "business_value": s.business_value, "story_points": s.story_points,
            "priority": s.priority, "status": s.status,
            "acceptance_criteria": s.acceptance_criteria or [],
            "assignee_id": s.assignee_id,
            "assignee_name": users.get(s.assignee_id) if s.assignee_id else None,
        }
        for s in stories
    ]


@router.post("/stories", status_code=status.HTTP_201_CREATED)
def create_story(project_id: str, payload: StoryCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "task:write")
    n = db.query(UserStory).filter(UserStory.project_id == project_id).count() + 1
    code = f"US-{n:03d}"
    while db.query(UserStory).filter(UserStory.project_id == project_id, UserStory.code == code).first():
        n += 1
        code = f"US-{n:03d}"
    story = UserStory(
        project_id=project_id,
        requirement_id=payload.requirement_id,
        code=code,
        title=payload.title.strip(),
        description=f"As a {payload.as_a}, I want {payload.i_want}, so that {payload.so_that}.",
        as_a=payload.as_a, i_want=payload.i_want, so_that=payload.so_that,
        business_value=payload.business_value, story_points=payload.story_points,
        priority=payload.priority, acceptance_criteria=payload.acceptance_criteria,
        status="backlog",
    )
    db.add(story)
    db.flush()
    if story.requirement_id:
        ensure_link(db, project_id, "requirement", story.requirement_id, "user_story", story.id, "derives")
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="story.created", entity_type="user_story", entity_id=story.id,
        summary=f"Created user story {story.code}: {story.title}",
    )
    db.commit()
    return {"id": story.id, "code": story.code, "title": story.title, "description": story.description, "status": story.status}


@router.get("/sprints")
def list_sprints(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    sprints = db.query(Sprint).filter(Sprint.project_id == project_id).order_by(Sprint.start_date.desc()).all()
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    out = []
    for sp in sprints:
        sp_tasks = [t for t in tasks if t.sprint_id == sp.id]
        planned = sum(t.story_points for t in sp_tasks)
        done = sum(t.story_points for t in sp_tasks if t.status == "done")
        out.append({
            "id": sp.id, "name": sp.name, "goal": sp.goal, "status": sp.status,
            "start_date": sp.start_date.isoformat(), "end_date": sp.end_date.isoformat(),
            "duration_days": sp.duration_days, "capacity_points": sp.capacity_points,
            "planned_points": planned, "completed_points": done or sp.completed_points,
            "task_count": len(sp_tasks),
            "done_count": sum(1 for t in sp_tasks if t.status == "done"),
            "blocked_count": sum(1 for t in sp_tasks if t.status == "blocked"),
        })
    return out


@router.post("/sprints", status_code=status.HTTP_201_CREATED)
def create_sprint(project_id: str, payload: SprintCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "sprint:manage")
    sp = Sprint(
        project_id=project_id, name=payload.name.strip(), goal=payload.goal,
        start_date=payload.start_date, end_date=payload.end_date,
        duration_days=payload.duration_days, capacity_points=payload.capacity_points,
        status="planned",
    )
    db.add(sp)
    db.flush()
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="sprint.created", entity_type="sprint", entity_id=sp.id,
        summary=f"Created sprint '{sp.name}' ({sp.capacity_points} pts capacity)",
    )
    db.commit()
    return {"id": sp.id, "name": sp.name, "status": sp.status}


@router.post("/sprints/{sprint_id}/start")
def start_sprint(project_id: str, sprint_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "sprint:manage")
    sp = db.query(Sprint).filter(Sprint.id == sprint_id, Sprint.project_id == project_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Sprint not found.")
    sp.status = "active"
    sp.started_at = datetime.now(timezone.utc)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="sprint.started", entity_type="sprint", entity_id=sp.id,
        summary=f"Started sprint '{sp.name}'",
    )
    db.commit()
    return {"id": sp.id, "status": sp.status}


@router.post("/sprints/{sprint_id}/complete")
def complete_sprint(project_id: str, sprint_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "sprint:manage")
    sp = db.query(Sprint).filter(Sprint.id == sprint_id, Sprint.project_id == project_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Sprint not found.")
    done_pts = sum(t.story_points for t in db.query(Task).filter(Task.sprint_id == sp.id, Task.status == "done").all())
    sp.completed_points = done_pts
    sp.status = "completed"
    sp.completed_at = datetime.now(timezone.utc)
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="sprint.completed", entity_type="sprint", entity_id=sp.id,
        summary=f"Completed sprint '{sp.name}' with {done_pts} pts delivered",
    )
    db.commit()
    return {"id": sp.id, "status": sp.status, "completed_points": done_pts}


@router.get("/tasks")
def list_tasks(project_id: str, sprint_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    q = db.query(Task).filter(Task.project_id == project_id)
    if sprint_id:
        q = q.filter(Task.sprint_id == sprint_id)
    tasks = q.order_by(Task.position, Task.code).all()
    users = {u.id: u.full_name for u in db.query(User).all()}
    stories = {s.id: s.code for s in db.query(UserStory).filter(UserStory.project_id == project_id).all()}
    deps = db.query(TaskDependency).filter(TaskDependency.task_id.in_([t.id for t in tasks] or ["_"])).all()
    dep_map: dict[str, list[str]] = {}
    for d in deps:
        dep_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

    return [
        {
            "id": t.id, "code": t.code, "sprint_id": t.sprint_id,
            "story_id": t.story_id, "story_code": stories.get(t.story_id) if t.story_id else None,
            "title": t.title, "description": t.description, "status": t.status,
            "priority": t.priority, "story_points": t.story_points,
            "estimated_hours": t.estimated_hours,
            "assignee_id": t.assignee_id,
            "assignee_name": users.get(t.assignee_id) if t.assignee_id else None,
            "required_skills": t.required_skills or [],
            "branch_name": t.branch_name, "blocker_reason": t.blocker_reason,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "position": t.position, "delay_count": t.delay_count,
            "depends_on": dep_map.get(t.id, []),
        }
        for t in tasks
    ]


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(project_id: str, payload: TaskCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "task:write")
    n = db.query(Task).filter(Task.project_id == project_id).count() + 101
    code = f"TASK-{n}"
    while db.query(Task).filter(Task.project_id == project_id, Task.code == code).first():
        n += 1
        code = f"TASK-{n}"
    task = Task(
        project_id=project_id, sprint_id=payload.sprint_id, story_id=payload.story_id,
        code=code, title=payload.title.strip(), description=payload.description,
        status="todo" if payload.sprint_id else "backlog",
        priority=payload.priority, story_points=payload.story_points,
        estimated_hours=payload.estimated_hours, assignee_id=payload.assignee_id,
        required_skills=payload.required_skills, due_date=payload.due_date,
        branch_name=payload.branch_name,
    )
    db.add(task)
    db.flush()
    if task.story_id:
        ensure_link(db, project_id, "user_story", task.story_id, "task", task.id, "implemented_by")
    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="task.created", entity_type="task", entity_id=task.id,
        summary=f"Created task {task.code}: {task.title}",
    )
    db.commit()
    return {"id": task.id, "code": task.code, "status": task.status, "title": task.title}


@router.patch("/tasks/{task_id}")
def update_task(project_id: str, task_id: str, payload: TaskUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "task:write")
    task = db.query(Task).filter(Task.id == task_id, Task.project_id == project_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "status" in updates:
        new_st = updates["status"]
        if new_st not in VALID_TASK_STATUSES or new_st not in ALLOWED_TRANSITIONS.get(task.status, set()):
            raise HTTPException(status_code=400, detail=f"Invalid status transition from '{task.status}' to '{new_st}'.")
        if new_st == "done":
            task.completed_at = datetime.now(timezone.utc)
    for k, v in updates.items():
        setattr(task, k, v)
    db.commit()
    ws_manager.broadcast_sync(f"project:{project_id}", "task.updated", {"task_id": task.id, "status": task.status})
    return {"id": task.id, "code": task.code, "status": task.status, "assignee_id": task.assignee_id}


@router.post("/tasks/{task_id}/move")
def move_task(project_id: str, task_id: str, payload: TaskMove, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "task:move")
    task = db.query(Task).filter(Task.id == task_id, Task.project_id == project_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if payload.status not in VALID_TASK_STATUSES:
        raise HTTPException(status_code=400, detail=f"Unknown task status '{payload.status}'.")
    if payload.status not in ALLOWED_TRANSITIONS.get(task.status, set()):
        raise HTTPException(status_code=400, detail=f"Transition {task.status} -> {payload.status} is not allowed.")

    old = task.status
    task.status = payload.status
    task.position = payload.position
    if payload.status == "blocked" and payload.blocker_reason:
        task.blocker_reason = payload.blocker_reason
    if payload.status == "done":
        task.completed_at = datetime.now(timezone.utc)

    record_activity(
        db, organization_id=p.organization_id, project_id=p.id, actor=user,
        action="task.moved", entity_type="task", entity_id=task.id,
        summary=f"Moved {task.code} from {old} to {payload.status}",
    )
    db.commit()
    ws_manager.broadcast_sync(f"project:{project_id}", "task.moved", {"task_id": task.id, "status": task.status})
    return {"id": task.id, "code": task.code, "status": task.status, "position": task.position}


@router.post("/tasks/{task_id}/dependencies")
def add_task_dependency(project_id: str, task_id: str, payload: DependencyCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "task:write")
    if task_id == payload.depends_on_task_id:
        raise HTTPException(status_code=400, detail="A task cannot depend on itself.")
    existing = db.query(TaskDependency).filter(
        TaskDependency.task_id == task_id,
        TaskDependency.depends_on_task_id == payload.depends_on_task_id,
    ).first()
    if not existing:
        db.add(TaskDependency(task_id=task_id, depends_on_task_id=payload.depends_on_task_id))
        db.commit()
    return {"message": "Dependency linked."}


@router.get("/sprints/{sprint_id}/retrospective")
def get_retrospective(project_id: str, sprint_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    retro = db.query(Retrospective).filter(Retrospective.project_id == project_id, Retrospective.sprint_id == sprint_id).first()
    if not retro:
        return None
    return {
        "id": retro.id, "sprint_id": retro.sprint_id,
        "went_well": retro.went_well, "needs_improvement": retro.needs_improvement,
        "action_items": retro.action_items, "ai_summary": retro.ai_summary,
        "metrics_snapshot": retro.metrics_snapshot, "created_at": retro.created_at.isoformat(),
    }


@router.post("/sprints/{sprint_id}/retrospective/generate")
def generate_retrospective(project_id: str, sprint_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p, _ = require_project_access(db, user, project_id, "ai:run")
    res = run_retrospective_analyst(db, p.id, p.organization_id, {"sprint_id": sprint_id})
    d = res.data
    existing = db.query(Retrospective).filter(Retrospective.sprint_id == sprint_id).first()
    if existing:
        existing.went_well = d.get("went_well", [])
        existing.needs_improvement = d.get("needs_improvement", [])
        existing.action_items = d.get("action_items", [])
        existing.ai_summary = res.summary
        existing.metrics_snapshot = {k: d.get(k) for k in ("planned_points", "completed_points", "completion_pct")}
        retro = existing
    else:
        retro = Retrospective(
            project_id=p.id, sprint_id=sprint_id,
            went_well=d.get("went_well", []),
            needs_improvement=d.get("needs_improvement", []),
            action_items=d.get("action_items", []),
            ai_summary=res.summary,
            metrics_snapshot={k: d.get(k) for k in ("planned_points", "completed_points", "completion_pct")},
        )
        db.add(retro)
    db.commit()
    return {
        "id": retro.id, "sprint_id": retro.sprint_id, "went_well": retro.went_well,
        "needs_improvement": retro.needs_improvement, "action_items": retro.action_items,
        "ai_summary": retro.ai_summary, "metrics_snapshot": retro.metrics_snapshot,
        "is_mock": res.is_mock,
    }


@router.get("/sprints/{sprint_id}/burndown")
def get_sprint_burndown(project_id: str, sprint_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(db, user, project_id, "project:view")
    snaps = db.query(SprintSnapshot).filter(SprintSnapshot.sprint_id == sprint_id).order_by(SprintSnapshot.snapshot_date).all()
    return [
        {
            "date": s.snapshot_date.strftime("%b %d"),
            "ideal": round(s.ideal_remaining, 1),
            "actual": round(s.actual_remaining, 1),
            "completed": round(s.completed_points, 1),
        }
        for s in snaps
    ]
