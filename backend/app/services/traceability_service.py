"""End-to-end SDLC traceability matrix and change impact analysis service."""

from sqlalchemy.orm import Session

from app.models import (
    Bug,
    Release,
    ReleaseItem,
    Requirement,
    Sprint,
    Task,
    TestCase,
    TraceLink,
    UserStory,
)


def ensure_link(
    db: Session,
    project_id: str,
    source_type: str,
    source_id: str,
    target_type: str,
    target_id: str,
    link_type: str = "implements",
) -> None:
    exists = (
        db.query(TraceLink)
        .filter(
            TraceLink.project_id == project_id,
            TraceLink.source_type == source_type,
            TraceLink.source_id == source_id,
            TraceLink.target_type == target_type,
            TraceLink.target_id == target_id,
            TraceLink.link_type == link_type,
        )
        .first()
    )
    if not exists:
        db.add(
            TraceLink(
                project_id=project_id,
                source_type=source_type,
                source_id=source_id,
                target_type=target_type,
                target_id=target_id,
                link_type=link_type,
            )
        )
        db.flush()


def build_traceability_matrix(db: Session, project_id: str) -> dict:
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).order_by(Requirement.code).all()
    stories = db.query(UserStory).filter(UserStory.project_id == project_id).all()
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    test_cases = db.query(TestCase).filter(TestCase.project_id == project_id).all()
    bugs = db.query(Bug).filter(Bug.project_id == project_id).all()
    releases = db.query(Release).filter(Release.project_id == project_id).all()
    release_items = (
        db.query(ReleaseItem)
        .join(Release, Release.id == ReleaseItem.release_id)
        .filter(Release.project_id == project_id)
        .all()
    )

    rel_by_id = {r.id: r for r in releases}
    stories_by_req: dict[str, list[UserStory]] = {}
    for s in stories:
        if s.requirement_id:
            stories_by_req.setdefault(s.requirement_id, []).append(s)

    tasks_by_story: dict[str, list[Task]] = {}
    for t in tasks:
        if t.story_id:
            tasks_by_story.setdefault(t.story_id, []).append(t)

    tcs_by_req: dict[str, list[TestCase]] = {}
    tcs_by_story: dict[str, list[TestCase]] = {}
    for tc in test_cases:
        if tc.requirement_id:
            tcs_by_req.setdefault(tc.requirement_id, []).append(tc)
        if tc.story_id:
            tcs_by_story.setdefault(tc.story_id, []).append(tc)

    bugs_by_req: dict[str, list[Bug]] = {}
    bugs_by_task: dict[str, list[Bug]] = {}
    bugs_by_tc: dict[str, list[Bug]] = {}
    for b in bugs:
        if b.requirement_id:
            bugs_by_req.setdefault(b.requirement_id, []).append(b)
        if b.task_id:
            bugs_by_task.setdefault(b.task_id, []).append(b)
        if b.test_case_id:
            bugs_by_tc.setdefault(b.test_case_id, []).append(b)

    rel_items_by_item: dict[tuple[str, str], list[Release]] = {}
    for ri in release_items:
        r = rel_by_id.get(ri.release_id)
        if r:
            rel_items_by_item.setdefault((ri.item_type, ri.item_id), []).append(r)

    rows = []
    nodes = []
    edges = []

    covered_reqs = 0
    for req in reqs:
        linked_stories = stories_by_req.get(req.id, [])
        linked_tasks: list[Task] = []
        linked_tcs_map: dict[str, TestCase] = {tc.id: tc for tc in tcs_by_req.get(req.id, [])}
        linked_bugs_map: dict[str, Bug] = {b.id: b for b in bugs_by_req.get(req.id, [])}
        linked_rels_map: dict[str, Release] = {}

        nodes.append({
            "id": f"req:{req.id}",
            "type": "requirement",
            "code": req.code,
            "label": req.title,
            "status": req.status,
        })

        for s in linked_stories:
            edges.append({"source": f"req:{req.id}", "target": f"story:{s.id}", "label": "derived_story"})
            for r in rel_items_by_item.get(("story", s.id), []):
                linked_rels_map[r.id] = r
            for tc in tcs_by_story.get(s.id, []):
                linked_tcs_map[tc.id] = tc
            for t in tasks_by_story.get(s.id, []):
                linked_tasks.append(t)
                for b in bugs_by_task.get(t.id, []):
                    linked_bugs_map[b.id] = b
                for r in rel_items_by_item.get(("task", t.id), []):
                    linked_rels_map[r.id] = r

        for tc in linked_tcs_map.values():
            for b in bugs_by_tc.get(tc.id, []):
                linked_bugs_map[b.id] = b

        has_test = len(linked_tcs_map) > 0
        if has_test:
            covered_reqs += 1

        rows.append({
            "requirement": {
                "id": req.id,
                "code": req.code,
                "title": req.title,
                "category": req.category,
                "priority": req.priority,
                "status": req.status,
                "version": req.version,
            },
            "stories": [{"id": s.id, "code": s.code, "title": s.title, "status": s.status} for s in linked_stories],
            "tasks": [{"id": t.id, "code": t.code, "title": t.title, "status": t.status} for t in linked_tasks],
            "test_cases": [
                {"id": tc.id, "code": tc.code, "title": tc.title, "status": tc.last_status}
                for tc in linked_tcs_map.values()
            ],
            "defects": [
                {"id": b.id, "code": b.code, "title": b.title, "severity": b.severity, "status": b.status}
                for b in linked_bugs_map.values()
            ],
            "releases": [
                {"id": r.id, "version": r.version, "name": r.name, "status": r.status}
                for r in linked_rels_map.values()
            ],
            "coverage_status": (
                "full"
                if linked_stories and linked_tasks and linked_tcs_map
                else "partial"
                if linked_stories or linked_tcs_map
                else "gap"
            ),
        })

    coverage_pct = round((covered_reqs / len(reqs)) * 100, 1) if reqs else 0.0
    return {
        "rows": rows,
        "summary": {
            "total_requirements": len(reqs),
            "requirements_with_tests": covered_reqs,
            "test_coverage_pct": coverage_pct,
            "orphan_stories": sum(1 for s in stories if not s.requirement_id),
            "unlinked_test_cases": sum(1 for tc in test_cases if not tc.requirement_id and not tc.story_id),
        },
        "graph_preview": {"nodes": nodes[:40], "edges": edges[:60]},
    }


def analyze_requirement_change_impact(db: Session, requirement: Requirement) -> dict:
    """Identify downstream artifacts potentially impacted when a requirement changes."""
    stories = db.query(UserStory).filter(UserStory.requirement_id == requirement.id).all()
    story_ids = [s.id for s in stories]

    tasks = (
        db.query(Task).filter(Task.story_id.in_(story_ids)).all() if story_ids else []
    )
    sprint_ids = list({t.sprint_id for t in tasks if t.sprint_id})
    sprints = (
        db.query(Sprint).filter(Sprint.id.in_(sprint_ids)).all() if sprint_ids else []
    )
    test_cases = (
        db.query(TestCase)
        .filter(
            (TestCase.requirement_id == requirement.id)
            | (TestCase.story_id.in_(story_ids) if story_ids else False)
        )
        .all()
    )
    task_ids = [t.id for t in tasks]
    bugs = (
        db.query(Bug)
        .filter(
            (Bug.requirement_id == requirement.id)
            | (Bug.task_id.in_(task_ids) if task_ids else False)
        )
        .all()
    )
    release_items = (
        db.query(ReleaseItem)
        .filter(
            ((ReleaseItem.item_type == "story") & (ReleaseItem.item_id.in_(story_ids) if story_ids else False))
            | ((ReleaseItem.item_type == "task") & (ReleaseItem.item_id.in_(task_ids) if task_ids else False))
        )
        .all()
    )
    release_ids = list({ri.release_id for ri in release_items})
    releases = db.query(Release).filter(Release.id.in_(release_ids)).all() if release_ids else []

    recommendations = []
    if stories:
        recommendations.append(f"Review {len(stories)} linked user stor{'y' if len(stories)==1 else 'ies'} for acceptance criteria alignment.")
    if sprints:
        recommendations.append(f"Alert Scrum Master for {len(sprints)} active/planned sprint(s) whose scope may shift.")
    if test_cases:
        recommendations.append(f"Update and re-execute {len(test_cases)} test case(s) to cover version v{requirement.version}.")
    if releases:
        recommendations.append(f"Re-evaluate release readiness for {', '.join(r.version for r in releases)}.")
    if not recommendations:
        recommendations.append("No downstream artifacts linked yet; generate user stories and test cases next.")

    return {
        "requirement_code": requirement.code,
        "requirement_title": requirement.title,
        "version": requirement.version,
        "affected_user_stories": [{"id": s.id, "code": s.code, "title": s.title, "status": s.status} for s in stories],
        "affected_tasks": [{"id": t.id, "code": t.code, "title": t.title, "status": t.status} for t in tasks],
        "affected_sprints": [{"id": sp.id, "name": sp.name, "status": sp.status} for sp in sprints],
        "affected_test_cases": [{"id": tc.id, "code": tc.code, "title": tc.title, "status": tc.last_status} for tc in test_cases],
        "affected_defects": [{"id": b.id, "code": b.code, "title": b.title, "severity": b.severity} for b in bugs],
        "affected_releases": [{"id": r.id, "version": r.version, "status": r.status} for r in releases],
        "risk_level": "high" if len(sprints) > 0 and len(releases) > 0 else "medium" if (stories or tasks) else "low",
        "recommendations": recommendations,
        "note": "No approved artifacts were automatically modified. Human review is required.",
    }
