"""Real database-driven dashboard, sprint analytics, and evidence-based release readiness calculations."""

from datetime import date, timedelta
from sqlalchemy.orm import Session

from app.models import (
    ActivityLog,
    AgentExecution,
    Bug,
    PipelineRun,
    Project,
    Release,
    Requirement,
    Sprint,
    SprintSnapshot,
    Task,
    TestCase,
    TestRun,
)


def compute_dashboard_metrics(db: Session, organization_id: str, project_id: str | None = None) -> dict:
    proj_q = db.query(Project).filter(
        Project.organization_id == organization_id, Project.is_archived.is_(False)
    )
    if project_id:
        proj_q = proj_q.filter(Project.id == project_id)
    projects = proj_q.all()
    project_ids = [p.id for p in projects]

    if not project_ids:
        return {
            "kpis": {
                "active_projects": 0,
                "open_requirements": 0,
                "active_sprints": 0,
                "tasks_completed": 0,
                "tasks_in_progress": 0,
                "overdue_tasks": 0,
                "open_bugs": 0,
                "test_pass_pct": 0.0,
                "sprint_velocity": 0.0,
                "release_readiness": 0.0,
                "cicd_pass_rate": 0.0,
            },
            "charts": {
                "burndown": [],
                "velocity": [],
                "task_distribution": [],
                "defect_trends": [],
                "test_results": [],
                "project_progress": [],
            },
            "recent_activity": [],
            "upcoming_deadlines": [],
            "ai_insights": [],
        }

    reqs = db.query(Requirement).filter(Requirement.project_id.in_(project_ids)).all()
    sprints = db.query(Sprint).filter(Sprint.project_id.in_(project_ids)).order_by(Sprint.start_date).all()
    tasks = db.query(Task).filter(Task.project_id.in_(project_ids)).all()
    bugs = db.query(Bug).filter(Bug.project_id.in_(project_ids)).all()
    test_cases = db.query(TestCase).filter(TestCase.project_id.in_(project_ids)).all()
    pipelines = (
        db.query(PipelineRun)
        .filter(PipelineRun.project_id.in_(project_ids))
        .order_by(PipelineRun.started_at.desc())
        .all()
    )
    releases = db.query(Release).filter(Release.project_id.in_(project_ids)).all()

    today = date.today()
    open_reqs = sum(1 for r in reqs if r.status in {"draft", "in_review"})
    active_sprints = [s for s in sprints if s.status == "active"]
    completed_sprints = [s for s in sprints if s.status == "completed"]
    tasks_completed = sum(1 for t in tasks if t.status == "done")
    tasks_in_progress = sum(1 for t in tasks if t.status in {"in_progress", "in_review", "testing"})
    overdue_tasks = sum(1 for t in tasks if t.due_date and t.due_date < today and t.status != "done")
    open_bugs = sum(1 for b in bugs if b.status not in {"verified", "closed"})
    critical_bugs = sum(1 for b in bugs if b.severity == "critical" and b.status not in {"verified", "closed"})

    executed_tcs = [tc for tc in test_cases if tc.last_status in {"passed", "failed", "blocked"}]
    passed_tcs = sum(1 for tc in executed_tcs if tc.last_status == "passed")
    test_pass_pct = round((passed_tcs / len(executed_tcs)) * 100, 1) if executed_tcs else 0.0

    avg_velocity = (
        round(sum(s.completed_points for s in completed_sprints) / len(completed_sprints), 1)
        if completed_sprints
        else 0.0
    )

    finished_pipes = [p for p in pipelines if p.status in {"success", "failed"}]
    cicd_pass_rate = (
        round((sum(1 for p in finished_pipes if p.status == "success") / len(finished_pipes)) * 100, 1)
        if finished_pipes
        else 0.0
    )

    avg_readiness = (
        round(sum(r.readiness_score for r in releases) / len(releases), 1)
        if releases
        else 0.0
    )

    # Burndown chart from active sprint snapshots (or generated from tasks if none exist)
    burndown = []
    if active_sprints:
        target_sprint = active_sprints[0]
        snaps = (
            db.query(SprintSnapshot)
            .filter(SprintSnapshot.sprint_id == target_sprint.id)
            .order_by(SprintSnapshot.snapshot_date)
            .all()
        )
        for sn in snaps:
            burndown.append({
                "date": sn.snapshot_date.strftime("%b %d"),
                "ideal": round(sn.ideal_remaining, 1),
                "actual": round(sn.actual_remaining, 1),
                "completed": round(sn.completed_points, 1),
            })

    # Velocity chart from sprints
    velocity = []
    for sp in sprints[-6:]:
        sp_tasks = [t for t in tasks if t.sprint_id == sp.id]
        planned = sum(t.story_points for t in sp_tasks) or sp.capacity_points
        completed = sum(t.story_points for t in sp_tasks if t.status == "done") or sp.completed_points
        velocity.append({
            "sprint": sp.name,
            "planned": planned,
            "completed": completed,
            "capacity": sp.capacity_points,
        })

    # Task status distribution
    status_order = [
        ("backlog", "Backlog"),
        ("todo", "To Do"),
        ("in_progress", "In Progress"),
        ("in_review", "In Review"),
        ("testing", "Testing"),
        ("done", "Done"),
        ("blocked", "Blocked"),
    ]
    task_distribution = [
        {"status": label, "key": key, "count": sum(1 for t in tasks if t.status == key)}
        for key, label in status_order
    ]

    # Defect severity breakdown
    defect_trends = []
    for sev in ["critical", "high", "medium", "low"]:
        defect_trends.append({
            "severity": sev.capitalize(),
            "open": sum(1 for b in bugs if b.severity == sev and b.status not in {"verified", "closed"}),
            "resolved": sum(1 for b in bugs if b.severity == sev and b.status in {"verified", "closed"}),
        })

    # Test execution results
    test_results = [
        {"status": "Passed", "count": sum(1 for tc in test_cases if tc.last_status == "passed")},
        {"status": "Failed", "count": sum(1 for tc in test_cases if tc.last_status == "failed")},
        {"status": "Blocked", "count": sum(1 for tc in test_cases if tc.last_status == "blocked")},
        {"status": "Not Run", "count": sum(1 for tc in test_cases if tc.last_status == "not_run")},
    ]

    # Project progress
    project_progress = []
    for p in projects:
        p_tasks = [t for t in tasks if t.project_id == p.id]
        total_pts = sum(t.story_points for t in p_tasks) or 1
        done_pts = sum(t.story_points for t in p_tasks if t.status == "done")
        project_progress.append({
            "id": p.id,
            "key": p.key,
            "name": p.name,
            "status": p.status,
            "progress_pct": round((done_pts / total_pts) * 100, 1) if p_tasks else 0.0,
            "total_tasks": len(p_tasks),
            "done_tasks": sum(1 for t in p_tasks if t.status == "done"),
        })

    # Recent activity
    act_q = db.query(ActivityLog).filter(ActivityLog.organization_id == organization_id)
    if project_id:
        act_q = act_q.filter(ActivityLog.project_id == project_id)
    activities = act_q.order_by(ActivityLog.created_at.desc()).limit(12).all()

    # Upcoming deadlines
    upcoming = []
    for t in sorted([x for x in tasks if x.due_date and x.status != "done"], key=lambda x: x.due_date)[:6]:
        upcoming.append({
            "type": "task",
            "code": t.code,
            "title": t.title,
            "due_date": t.due_date.isoformat(),
            "priority": t.priority,
            "overdue": t.due_date < today,
        })
    for r in [x for x in releases if x.target_date and x.status != "released"]:
        upcoming.append({
            "type": "release",
            "code": r.version,
            "title": r.name,
            "due_date": r.target_date.isoformat(),
            "priority": "high",
            "overdue": r.target_date < today,
        })
    upcoming.sort(key=lambda x: x["due_date"])

    # Live data-driven AI insights (computed directly from real DB anomalies)
    ai_insights = []
    if critical_bugs > 0:
        ai_insights.append({
            "severity": "critical",
            "agent": "Release Manager",
            "title": f"{critical_bugs} unresolved critical defect(s) blocking release readiness",
            "detail": "Run the Bug Investigator agent to analyze stack traces and verify root causes before shipping.",
        })
    blocked_tasks = [t for t in tasks if t.status == "blocked"]
    if blocked_tasks:
        ai_insights.append({
            "severity": "warning",
            "agent": "Scrum Master",
            "title": f"{len(blocked_tasks)} blocked sprint task(s) need attention",
            "detail": f"Blocked items: {', '.join(t.code for t in blocked_tasks[:4])}.",
        })
    failed_pipes = [p for p in pipelines[:5] if p.status == "failed"]
    if failed_pipes:
        ai_insights.append({
            "severity": "warning",
            "agent": "CI/CD Analyst",
            "title": f"{len(failed_pipes)} recent pipeline failure(s) detected",
            "detail": f"Latest failure on branch '{failed_pipes[0].branch}'. Inspect logs in CI/CD Monitoring.",
        })
    if open_reqs > 0:
        ai_insights.append({
            "severity": "info",
            "agent": "Requirement Analyst",
            "title": f"{open_reqs} requirement(s) awaiting review or approval",
            "detail": "Review ambiguity and conflict checks before promoting requirements into sprint planning.",
        })
    recent_runs = (
        db.query(AgentExecution)
        .filter(AgentExecution.project_id.in_(project_ids))
        .count()
    )
    if not ai_insights:
        ai_insights.append({
            "severity": "info",
            "agent": "Orchestrator",
            "title": "Project metrics look healthy",
            "detail": f"{recent_runs} multi-agent execution(s) recorded in this scope.",
        })

    return {
        "kpis": {
            "active_projects": len(projects),
            "open_requirements": open_reqs,
            "active_sprints": len(active_sprints),
            "tasks_completed": tasks_completed,
            "tasks_in_progress": tasks_in_progress,
            "overdue_tasks": overdue_tasks,
            "open_bugs": open_bugs,
            "test_pass_pct": test_pass_pct,
            "sprint_velocity": avg_velocity,
            "release_readiness": avg_readiness,
            "cicd_pass_rate": cicd_pass_rate,
        },
        "charts": {
            "burndown": burndown,
            "velocity": velocity,
            "task_distribution": task_distribution,
            "defect_trends": defect_trends,
            "test_results": test_results,
            "project_progress": project_progress,
        },
        "recent_activity": [
            {
                "id": a.id,
                "actor_name": a.actor_name,
                "action": a.action,
                "entity_type": a.entity_type,
                "summary": a.summary,
                "created_at": a.created_at.isoformat(),
            }
            for a in activities
        ],
        "upcoming_deadlines": upcoming[:8],
        "ai_insights": ai_insights,
    }


def evaluate_release_readiness(db: Session, release: Release) -> dict:
    """Compute evidence-based release readiness score and gate checks from live DB records."""
    pid = release.project_id
    bugs = db.query(Bug).filter(Bug.project_id == pid).all()
    tcs = db.query(TestCase).filter(TestCase.project_id == pid).all()
    pipes = (
        db.query(PipelineRun)
        .filter(PipelineRun.project_id == pid)
        .order_by(PipelineRun.started_at.desc())
        .limit(5)
        .all()
    )

    critical_open = [b for b in bugs if b.severity == "critical" and b.status not in {"verified", "closed"}]
    high_open = [b for b in bugs if b.severity == "high" and b.status not in {"verified", "closed"}]
    executed = [tc for tc in tcs if tc.last_status in {"passed", "failed", "blocked"}]
    passed = [tc for tc in executed if tc.last_status == "passed"]
    pass_rate = (len(passed) / len(executed) * 100) if executed else 0.0
    latest_pipe = pipes[0] if pipes else None

    gates = [
        {
            "name": "Zero Critical Open Defects",
            "status": "pass" if len(critical_open) == 0 else "fail",
            "evidence": f"{len(critical_open)} critical defect(s) unresolved"
            + (f" ({', '.join(b.code for b in critical_open)})" if critical_open else ""),
            "weight": 35,
            "score": 35.0 if len(critical_open) == 0 else 0.0,
        },
        {
            "name": "Test Pass Rate >= 85%",
            "status": "pass" if pass_rate >= 85 else "warn" if pass_rate >= 70 else "fail",
            "evidence": f"{pass_rate:.1f}% passed ({len(passed)}/{len(executed)} executed test cases)",
            "weight": 30,
            "score": round(min(30.0, (pass_rate / 100.0) * 30.0), 1),
        },
        {
            "name": "Latest CI/CD Pipeline Passing",
            "status": "pass" if (latest_pipe and latest_pipe.status == "success") else "fail" if latest_pipe else "warn",
            "evidence": (
                f"Latest run on '{latest_pipe.branch}' is '{latest_pipe.status}' (SHA {latest_pipe.commit_sha[:7]})"
                if latest_pipe
                else "No CI/CD runs recorded"
            ),
            "weight": 25,
            "score": 25.0 if (latest_pipe and latest_pipe.status == "success") else 10.0 if not latest_pipe else 0.0,
        },
        {
            "name": "High-Severity Defect Threshold (<= 2)",
            "status": "pass" if len(high_open) <= 2 else "warn",
            "evidence": f"{len(high_open)} high-severity defect(s) open",
            "weight": 10,
            "score": 10.0 if len(high_open) <= 2 else 4.0,
        },
    ]

    total_score = round(sum(g["score"] for g in gates), 1)
    if len(critical_open) > 0 or (latest_pipe and latest_pipe.status == "failed"):
        recommendation = "BLOCK — Resolve critical defects and/or CI/CD failures before releasing."
        status_rec = "blocked"
    elif total_score >= 85:
        recommendation = "GO — All mandatory quality gates satisfied with recorded evidence."
        status_rec = "ready"
    else:
        recommendation = "CAUTION — Additional testing and defect triage recommended prior to release."
        status_rec = "candidate"

    return {
        "release_version": release.version,
        "readiness_score": total_score,
        "recommended_status": status_rec,
        "recommendation": recommendation,
        "gates": gates,
        "evidence_summary": {
            "critical_open_bugs": len(critical_open),
            "high_open_bugs": len(high_open),
            "test_pass_rate": round(pass_rate, 1),
            "total_test_cases": len(tcs),
            "latest_pipeline_status": latest_pipe.status if latest_pipe else "none",
        },
    }
