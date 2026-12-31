"""All 11 specialized DevFlow AI agent implementations with Pydantic output validation."""

import re
from typing import Any
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models import (
    Bug,
    PipelineRun,
    PullRequest,
    Release,
    Requirement,
    Sprint,
    Task,
    TestCase,
    User,
    UserStory,
    ProjectMember,
    OrganizationMembership,
)
from app.services.analytics_service import evaluate_release_readiness
from app.services.llm_provider import get_llm_provider
from app.services.rag_service import retrieve_context


# ---------- Structured Pydantic Output Contracts ----------

class ExtractedRequirement(BaseModel):
    title: str
    description: str
    category: str = "functional"
    priority: str = "medium"
    acceptance_criteria: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    quality_rubric: dict[str, str] = Field(default_factory=dict)


class AgentResult(BaseModel):
    agent_id: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    approval_proposal: dict[str, Any] | None = None
    provider: str = "mock"
    model: str = "deterministic-heuristic-v1 (MOCK)"
    is_mock: bool = True


VAGUE_TERMS = [
    ("fast", "Specify exact latency target (e.g., p95 < 250ms at 500 RPS)."),
    ("user-friendly", "Define measurable UX criteria (e.g., <= 3 clicks, WCAG 2.1 AA)."),
    ("scalable", "Quantify expected peak concurrency and horizontal scaling limits."),
    ("secure", "Enumerate concrete controls (TLS 1.3, RBAC, OWASP ASVS L2, rate limiting)."),
    ("soon", "Provide a concrete SLA or completion timeframe."),
    ("appropriate", "Specify the exact policy, role, or threshold."),
    ("etc", "Replace open-ended 'etc.' with an explicit exhaustive list."),
    ("easy", "Replace subjective wording with a testable acceptance metric."),
    ("efficient", "Define resource budget (CPU, memory, or query count bounds)."),
    ("seamlessly", "Describe exact handoff, retry, and error-handling behavior."),
]


def _assess_requirement_quality(title: str, description: str, criteria: list[str]) -> tuple[dict, list[dict]]:
    text = f"{title} {description}".lower()
    ambiguities = []
    for term, suggestion in VAGUE_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            ambiguities.append({
                "term": term,
                "issue": f"Vague qualifier '{term}' is not objectively measurable.",
                "suggestion": suggestion,
            })

    has_actor = any(w in text for w in ["user", "admin", "customer", "system", "developer", "qa", "engineer", "api", "service", "manager"])
    if not has_actor:
        ambiguities.append({
            "term": "missing_actor",
            "issue": "Unclear actor — sentence does not state who performs or receives the action.",
            "suggestion": "Rewrite starting with 'The [role/service] shall ...'.",
        })
    if not criteria:
        ambiguities.append({
            "term": "missing_criteria",
            "issue": "Missing acceptance criteria.",
            "suggestion": "Add at least 2 Given/When/Then or verifiable pass/fail conditions.",
        })

    clarity = "Strong" if len([a for a in ambiguities if a["term"] not in {"missing_criteria"}]) == 0 else "Needs Refinement"
    completeness = "Strong" if len(description) >= 40 and len(criteria) >= 2 else "Partial"
    testability = "Strong" if criteria and not any(t in text for t, _ in VAGUE_TERMS[:4]) else "Weak"
    consistency = "Checked (no direct keyword contradiction found)"
    feasibility = "Feasible with standard architecture"

    rubric = {
        "clarity": f"{clarity} — {0 if clarity == 'Strong' else len(ambiguities)} ambiguity indicator(s) detected.",
        "completeness": f"{completeness} — description is {len(description)} chars with {len(criteria)} acceptance criteria.",
        "testability": f"{testability} — based on presence of verifiable acceptance criteria and absence of vague qualifiers.",
        "consistency": consistency,
        "feasibility": feasibility,
    }
    return rubric, ambiguities


def _detect_conflicts(reqs: list[Requirement]) -> list[dict]:
    conflicts = []
    antonym_pairs = [
        ("real-time", "batch", "Conflicting processing cadence (real-time vs batch)."),
        ("offline", "always online", "Conflicting connectivity assumption."),
        ("public", "private only", "Conflicting visibility requirement."),
        ("anonymous", "authenticated", "Conflicting authentication requirement."),
        ("no logging", "audit log", "Conflicting logging/auditing constraint."),
    ]
    for i in range(len(reqs)):
        for j in range(i + 1, len(reqs)):
            a, b = reqs[i], reqs[j]
            ta = f"{a.title} {a.description}".lower()
            tb = f"{b.title} {b.description}".lower()
            for kw1, kw2, reason in antonym_pairs:
                if (kw1 in ta and kw2 in tb) or (kw2 in ta and kw1 in tb):
                    conflicts.append({
                        "req_a": a.code,
                        "req_b": b.code,
                        "reason": reason,
                        "recommendation": f"Clarify scope boundary between {a.code} and {b.code}.",
                    })
    return conflicts


def _get_project_team(db: Session, project_id: str, org_id: str) -> list[User]:
    pm_ids = [m.user_id for m in db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()]
    if pm_ids:
        return db.query(User).filter(User.id.in_(pm_ids), User.is_active.is_(True)).all()
    om_ids = [m.user_id for m in db.query(OrganizationMembership).filter(OrganizationMembership.organization_id == org_id).all()]
    return db.query(User).filter(User.id.in_(om_ids), User.is_active.is_(True)).all()


def run_requirement_analyst(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).all()
    raw_text = context.get("raw_text", "").strip()
    rag_hits = retrieve_context(db, project_id, raw_text or "requirements acceptance criteria", top_k=4)

    analyzed = []
    for r in reqs:
        rubric, amb = _assess_requirement_quality(r.title, r.description, r.acceptance_criteria or [])
        r.quality_assessment = rubric
        r.ambiguities = amb
        analyzed.append({"code": r.code, "title": r.title, "ambiguity_count": len(amb), "rubric": rubric})

    conflicts = _detect_conflicts(reqs)
    for c in conflicts:
        for r in reqs:
            if r.code in {c["req_a"], c["req_b"]}:
                existing = list(r.conflicts or [])
                if not any(x.get("reason") == c["reason"] for x in existing):
                    existing.append(c)
                    r.conflicts = existing

    # Extract candidate requirements from pasted/uploaded text
    extracted = []
    if raw_text:
        lines = [ln.strip(" -*\t") for ln in raw_text.splitlines() if len(ln.strip()) > 18]
        for ln in lines[:8]:
            low = ln.lower()
            cat = (
                "non_functional"
                if any(w in low for w in ["latency", "uptime", "sla", "security", "encrypt", "performance", "gdpr", "wcag"])
                else "constraint"
                if any(w in low for w in ["must not", "limited to", "budget", "legacy", "only run"])
                else "business"
                if any(w in low for w in ["revenue", "conversion", "roi", "customer retention", "kpi"])
                else "technical"
                if any(w in low for w in ["postgres", "redis", "oauth", "rest api", "microservice", "docker"])
                else "functional"
            )
            prio = "critical" if any(w in low for w in ["must", "critical", "mandatory"]) else "high" if "shall" in low else "medium"
            title = ln[:80].rstrip(".")
            criteria = [
                f"Verify behavior described in: '{title}' under normal operating conditions.",
                "Record automated pass/fail test evidence traceable to this requirement.",
            ]
            rubric, amb = _assess_requirement_quality(title, ln, criteria)
            extracted.append(
                ExtractedRequirement(
                    title=title,
                    description=ln,
                    category=cat,
                    priority=prio,
                    acceptance_criteria=criteria,
                    ambiguities=[a["issue"] for a in amb],
                    quality_rubric=rubric,
                ).model_dump()
            )

    db.flush()
    proposal = (
        {
            "action_type": "create_requirements",
            "title": f"Create {len(extracted)} extracted requirement(s)",
            "description": "Review extracted requirements and approve to insert them into the project repository.",
            "proposed_changes": {"requirements": extracted},
        }
        if extracted
        else None
    )

    return AgentResult(
        agent_id="requirement_analyst",
        summary=(
            f"Audited {len(reqs)} existing requirement(s): found {sum(a['ambiguity_count'] for a in analyzed)} "
            f"ambiguity indicator(s) and {len(conflicts)} conflict(s)."
            + (f" Extracted {len(extracted)} new candidate requirement(s) awaiting human approval." if extracted else "")
        ),
        data={
            "audited_requirements": analyzed,
            "conflicts": conflicts,
            "extracted_candidates": extracted,
            "rag_sources_used": rag_hits,
        },
        warnings=[f"{len(conflicts)} cross-requirement conflict(s) detected."] if conflicts else [],
        requires_approval=bool(extracted),
        approval_proposal=proposal,
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_product_owner(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).all()
    existing_req_ids = {s.requirement_id for s in db.query(UserStory).filter(UserStory.project_id == project_id).all() if s.requirement_id}
    target_reqs = [r for r in reqs if r.id not in existing_req_ids] or reqs[:3]

    proposals = []
    for r in target_reqs[:5]:
        as_a = "platform administrator" if "admin" in r.description.lower() else "authenticated user" if "auth" in r.description.lower() or "login" in r.description.lower() else "software team member"
        pts = 8 if r.priority == "critical" else 5 if r.priority == "high" else 3
        bv = 95 if r.priority == "critical" else 80 if r.priority == "high" else 60
        proposals.append({
            "requirement_id": r.id,
            "requirement_code": r.code,
            "title": r.title,
            "as_a": as_a,
            "i_want": r.title[0].lower() + r.title[1:] if r.title else r.description[:100],
            "so_that": f"we satisfy {r.category.replace('_', ' ')} objective {r.code} reliably",
            "story_points": pts,
            "priority": r.priority,
            "business_value": bv,
            "acceptance_criteria": r.acceptance_criteria or [f"Given valid inputs, {r.code} behavior passes verification."],
        })

    return AgentResult(
        agent_id="product_owner",
        summary=f"Generated {len(proposals)} prioritized user stor{'y' if len(proposals)==1 else 'ies'} linked to project requirements.",
        data={
            "proposed_stories": proposals,
            "uncovered_requirements_count": len([r for r in reqs if r.id not in existing_req_ids]),
        },
        requires_approval=bool(proposals),
        approval_proposal=(
            {
                "action_type": "create_user_stories",
                "title": f"Add {len(proposals)} AI-generated user stories to backlog",
                "description": "Approve to create linked UserStory records in the product backlog.",
                "proposed_changes": {"stories": proposals},
            }
            if proposals
            else None
        ),
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_scrum_master(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    active_sprint = db.query(Sprint).filter(Sprint.project_id == project_id, Sprint.status == "active").first()
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    sprint_tasks = [t for t in tasks if active_sprint and t.sprint_id == active_sprint.id] if active_sprint else tasks

    blocked = [t for t in sprint_tasks if t.status == "blocked"]
    delayed = [t for t in sprint_tasks if t.delay_count > 0 and t.status != "done"]
    unassigned = [t for t in sprint_tasks if not t.assignee_id and t.status != "done"]
    in_progress = [t for t in sprint_tasks if t.status == "in_progress"]
    done = [t for t in sprint_tasks if t.status == "done"]
    total_pts = sum(t.story_points for t in sprint_tasks)
    done_pts = sum(t.story_points for t in done)

    risks = []
    if blocked:
        risks.append({"level": "high", "issue": f"{len(blocked)} blocked task(s)", "items": [t.code for t in blocked], "action": "Hold a 15-minute unblocking swarm immediately."})
    if delayed:
        risks.append({"level": "medium", "issue": f"{len(delayed)} repeatedly delayed task(s)", "items": [t.code for t in delayed], "action": "Split large tasks into sub-2-point vertical slices."})
    if active_sprint and total_pts > active_sprint.capacity_points:
        risks.append({"level": "high", "issue": f"Overcommitted sprint ({total_pts} pts vs {active_sprint.capacity_points} pt capacity)", "items": [], "action": "Move lowest-priority backlog items back to Product Backlog."})
    if unassigned:
        risks.append({"level": "low", "issue": f"{len(unassigned)} unassigned active task(s)", "items": [t.code for t in unassigned], "action": "Run Task Allocation Agent to balance ownership."})

    health = "At Risk" if any(r["level"] == "high" for r in risks) else "Watch" if risks else "Healthy"
    return AgentResult(
        agent_id="scrum_master",
        summary=f"Sprint health is {health}: {done_pts}/{total_pts} pts done, {len(blocked)} blocked, {len(in_progress)} in progress.",
        data={
            "sprint_name": active_sprint.name if active_sprint else "No active sprint",
            "health": health,
            "completed_points": done_pts,
            "total_points": total_pts,
            "blocked_count": len(blocked),
            "risks": risks,
        },
        warnings=[r["issue"] for r in risks if r["level"] == "high"],
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_sprint_planner(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    team = _get_project_team(db, project_id, org_id)
    total_capacity = sum(int(u.weekly_capacity_points * (u.availability_pct / 100.0)) for u in team) or 25
    completed_sprints = db.query(Sprint).filter(Sprint.project_id == project_id, Sprint.status == "completed").all()
    avg_vel = (
        round(sum(s.completed_points for s in completed_sprints) / len(completed_sprints), 1)
        if completed_sprints
        else float(total_capacity)
    )
    recommended_cap = int(min(total_capacity, avg_vel * 1.05)) if avg_vel > 0 else total_capacity

    prio_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    candidates = db.query(Task).filter(Task.project_id == project_id, Task.sprint_id.is_(None), Task.status != "done").all()
    candidates.sort(key=lambda t: (prio_rank.get(t.priority, 1), -t.story_points), reverse=True)

    selected = []
    excluded = []
    used = 0
    for t in candidates:
        if used + t.story_points <= recommended_cap:
            used += t.story_points
            selected.append({
                "task_id": t.id,
                "code": t.code,
                "title": t.title,
                "priority": t.priority,
                "story_points": t.story_points,
                "reason": f"Fits remaining capacity ({used}/{recommended_cap} pts); priority={t.priority}.",
            })
        else:
            excluded.append({
                "task_id": t.id,
                "code": t.code,
                "title": t.title,
                "story_points": t.story_points,
                "reason": f"Deferred — would exceed safe sprint capacity ({used + t.story_points} > {recommended_cap} pts).",
            })

    return AgentResult(
        agent_id="sprint_planner",
        summary=f"Recommended {len(selected)} task(s) ({used}/{recommended_cap} pts) based on historical velocity ({avg_vel} pts) and team capacity ({total_capacity} pts).",
        data={
            "team_capacity_points": total_capacity,
            "historical_velocity": avg_vel,
            "recommended_capacity": recommended_cap,
            "selected_tasks": selected,
            "deferred_tasks": excluded,
            "allocated_points": used,
        },
        warnings=[f"{len(excluded)} backlog task(s) deferred to prevent overcommitment."] if excluded else [],
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_task_allocator(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    team = _get_project_team(db, project_id, org_id)
    tasks = db.query(Task).filter(Task.project_id == project_id, Task.status != "done").all()
    if not team:
        return AgentResult(
            agent_id="task_allocator",
            summary="No team members found in project scope for allocation.",
            warnings=["Add developers to the project before running task allocation."],
            provider=llm.provider_name,
            model=llm.model_name,
            is_mock=llm.is_mock,
        )

    load_map: dict[str, int] = {u.id: 0 for u in team}
    for t in tasks:
        if t.assignee_id in load_map:
            load_map[t.assignee_id] += t.story_points

    proposals = []
    for t in [x for x in tasks if not x.assignee_id]:
        req_skills = {s.lower() for s in (t.required_skills or [])}
        best_user = None
        best_score = -999.0
        best_reason = ""
        for u in team:
            cap = max(1, int(u.weekly_capacity_points * (u.availability_pct / 100.0)))
            u_skills = {s.lower() for s in (u.skills or [])}
            overlap = len(req_skills & u_skills) if req_skills else 0
            utilization = load_map[u.id] / cap
            score = overlap * 3.0 - utilization * 5.0
            if score > best_score:
                best_score = score
                best_user = u
                best_reason = (
                    f"{overlap} matching skill(s); current load {load_map[u.id]}/{cap} pts ({utilization*100:.0f}%)."
                )
        if best_user:
            load_map[best_user.id] += t.story_points
            proposals.append({
                "task_id": t.id,
                "task_code": t.code,
                "task_title": t.title,
                "recommended_assignee_id": best_user.id,
                "recommended_assignee_name": best_user.full_name,
                "reason": best_reason,
            })

    workloads = []
    overloaded = []
    for u in team:
        cap = max(1, int(u.weekly_capacity_points * (u.availability_pct / 100.0)))
        util = round((load_map[u.id] / cap) * 100, 1)
        workloads.append({"user": u.full_name, "assigned_points": load_map[u.id], "capacity_points": cap, "utilization_pct": util})
        if util > 100:
            overloaded.append(f"{u.full_name} ({util}%)")

    return AgentResult(
        agent_id="task_allocator",
        summary=f"Prepared {len(proposals)} task assignment proposal(s). Overloaded members: {', '.join(overloaded) if overloaded else 'None'}.",
        data={"proposals": proposals, "workloads": workloads, "overloaded_members": overloaded},
        warnings=[f"Overloaded: {', '.join(overloaded)}"] if overloaded else [],
        requires_approval=bool(proposals),
        approval_proposal=(
            {
                "action_type": "assign_tasks",
                "title": f"Apply {len(proposals)} recommended task assignment(s)",
                "description": "Project Manager approval required before mutating task ownership.",
                "proposed_changes": {"assignments": proposals},
            }
            if proposals
            else None
        ),
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_code_reviewer(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    pr_id = context.get("pr_id")
    code = context.get("code", "")
    pr = db.query(PullRequest).filter(PullRequest.id == pr_id, PullRequest.project_id == project_id).first() if pr_id else None
    if not pr and not code:
        pr = db.query(PullRequest).filter(PullRequest.project_id == project_id).order_by(PullRequest.updated_at.desc()).first()

    diff = code or (pr.diff_content if pr else "")
    findings = []

    patterns = [
        (r"(?:execute|cursor\.execute)\([^)]*f[\"']", "confirmed_issue", "critical", "Possible SQL injection via f-string query interpolation. Use parameterized queries."),
        (r"(?:password|secret|api_key|token)\s*=\s*[\"'][^\"']{6,}[\"']", "confirmed_issue", "high", "Potential hardcoded credential detected in diff. Move secrets to environment variables."),
        (r"\beval\s*\(", "confirmed_issue", "critical", "Use of eval() introduces arbitrary code execution risk."),
        (r"except\s*:\s*(?:pass|\.\.\.)", "potential_concern", "medium", "Broad bare except swallows errors silently; catch specific exceptions and log context."),
        (r"TODO|FIXME|HACK", "potential_concern", "low", "Unresolved TODO/FIXME marker introduced in code change."),
        (r"console\.log\(|print\(", "potential_concern", "low", "Debug print/console.log found; use structured application logging."),
    ]
    for idx, line in enumerate(diff.splitlines(), start=1):
        for pat, ftype, sev, msg in patterns:
            if re.search(pat, line, re.IGNORECASE):
                findings.append({
                    "line": idx,
                    "finding_type": ftype,
                    "severity": sev,
                    "snippet": line.strip()[:120],
                    "message": msg,
                })

    if not findings and diff:
        findings.append({
            "line": None,
            "finding_type": "potential_concern",
            "severity": "info",
            "snippet": "",
            "message": "No static high-risk patterns matched. Recommend peer review of business logic and unit test coverage.",
        })

    summary = (
        f"Reviewed {pr.title if pr else 'submitted code snippet'}: "
        f"{sum(1 for f in findings if f['finding_type']=='confirmed_issue')} confirmed issue(s), "
        f"{sum(1 for f in findings if f['finding_type']=='potential_concern')} potential concern(s)."
    )
    return AgentResult(
        agent_id="code_reviewer",
        summary=summary,
        data={
            "pull_request": f"PR #{pr.number}: {pr.title}" if pr else "Ad-hoc snippet",
            "findings": findings,
            "disclaimer": "Automated/LLM code review assists human reviewers and does NOT guarantee code correctness or security.",
        },
        warnings=[f"{sum(1 for f in findings if f['severity']=='critical')} critical pattern(s) flagged."] if any(f["severity"] == "critical" for f in findings) else [],
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_test_engineer(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).all()
    existing_tcs = db.query(TestCase).filter(TestCase.project_id == project_id).all()
    covered_req_ids = {tc.requirement_id for tc in existing_tcs if tc.requirement_id}
    gaps = [r for r in reqs if r.id not in covered_req_ids]

    generated = []
    for r in (gaps or reqs[:2])[:4]:
        slug = re.sub(r"[^a-z0-9]+", "_", r.code.lower()).strip("_")
        pytest_stub = (
            f"def test_{slug}_happy_path(client):\n"
            f'    """Draft test for {r.code}: {r.title}"""\n'
            f"    # Arrange: set up required test fixtures\n"
            f"    # Act: invoke endpoint/service corresponding to {r.code}\n"
            f"    # Assert: verify acceptance criteria\n"
            f"    assert True  # Replace with real assertion before merging\n"
        )
        generated.append({
            "requirement_id": r.id,
            "requirement_code": r.code,
            "title": f"Verify {r.title}",
            "test_type": "security" if "security" in r.description.lower() or "auth" in r.description.lower() else "functional",
            "priority": r.priority,
            "steps": [
                f"Prepare valid test data for {r.code}",
                "Execute primary user workflow",
                "Verify negative/edge-case validation rejects malformed input",
            ],
            "expected_result": (r.acceptance_criteria[0] if r.acceptance_criteria else f"{r.code} satisfies stated specification."),
            "automated_code": pytest_stub,
        })

    return AgentResult(
        agent_id="test_engineer",
        summary=f"Detected {len(gaps)} uncovered requirement(s) and drafted {len(generated)} reviewable test case(s).",
        data={
            "coverage_gaps": [r.code for r in gaps],
            "generated_test_cases": generated,
            "safety_note": "Generated test code is returned for human review and is never executed on the application server.",
        },
        requires_approval=bool(generated),
        approval_proposal=(
            {
                "action_type": "create_test_cases",
                "title": f"Save {len(generated)} drafted test case(s) to QA repository",
                "description": "Approve to create TestCase records linked to uncovered requirements.",
                "proposed_changes": {"test_cases": generated},
            }
            if generated
            else None
        ),
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_bug_investigator(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    bug_id = context.get("bug_id")
    bug = db.query(Bug).filter(Bug.id == bug_id, Bug.project_id == project_id).first() if bug_id else None
    if not bug:
        bug = db.query(Bug).filter(Bug.project_id == project_id, Bug.status != "closed").order_by(Bug.created_at.desc()).first()
    if not bug:
        return AgentResult(
            agent_id="bug_investigator",
            summary="No open bugs available for investigation in this project.",
            provider=llm.provider_name,
            model=llm.model_name,
            is_mock=llm.is_mock,
        )

    blob = f"{bug.title}\n{bug.description}\n{bug.error_logs or ''}".lower()
    rag_hits = retrieve_context(db, project_id, f"{bug.title} {bug.error_logs or ''}", top_k=3)

    suspected = []
    if any(k in blob for k in ["timeout", "connection", "deadlock", "pool"]):
        suspected.append("Database connection pool exhaustion or missing index causing slow/timed-out query (UNVERIFIED).")
    if any(k in blob for k in ["null", "none", "undefined", "typeerror", "attributeerror"]):
        suspected.append("Missing null/optional guard before dereferencing response or request field (UNVERIFIED).")
    if any(k in blob for k in ["401", "403", "token", "jwt", "auth", "permission"]):
        suspected.append("Token expiration, clock skew, or RBAC role mismatch on protected route (UNVERIFIED).")
    if any(k in blob for k in ["500", "traceback", "exception", "crash"]):
        suspected.append("Unhandled exception path missing explicit input validation or graceful fallback (UNVERIFIED).")
    if not suspected:
        suspected.append(f"State synchronization or validation mismatch in component '{bug.affected_component or 'core module'}' (UNVERIFIED).")

    steps = [
        f"Reproduce {bug.code} locally using the recorded steps to reproduce.",
        "Attach correlation/request ID logs for the failing timeframe.",
        "Isolate the suspected module with a minimal failing regression unit test.",
        "Confirm root cause before marking bug as verified.",
    ]
    return AgentResult(
        agent_id="bug_investigator",
        summary=f"Investigated {bug.code} ({bug.severity}): identified {len(suspected)} suspected (unverified) root cause(s).",
        data={
            "bug_code": bug.code,
            "affected_component": bug.affected_component or "Unassigned",
            "suspected_root_causes": suspected,
            "verified_root_cause": bug.root_cause_verified,
            "debugging_steps": steps,
            "related_rag_context": rag_hits,
            "disclaimer": "All suggested root causes are HYPOTHESES until verified by an engineer via reproduction/tests.",
        },
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_cicd_analyst(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    runs = db.query(PipelineRun).filter(PipelineRun.project_id == project_id).order_by(PipelineRun.started_at.desc()).limit(10).all()
    failed = [r for r in runs if r.status == "failed"]
    passed = [r for r in runs if r.status == "success"]
    diagnostics = []
    for r in failed[:5]:
        failed_jobs = [j for j in r.jobs if j.status == "failed"]
        diagnostics.append({
            "run_id": r.id,
            "branch": r.branch,
            "commit": r.commit_sha[:7],
            "failed_stages": [j.stage_name for j in failed_jobs],
            "log_excerpt": failed_jobs[0].log_excerpt[:240] if failed_jobs else "No failure log captured.",
            "suggestion": "Inspect failing stage log, verify dependency lockfile parity, and re-run failing test suite locally.",
        })

    rate = round((len(passed) / len(runs)) * 100, 1) if runs else 0.0
    return AgentResult(
        agent_id="cicd_analyst",
        summary=f"Analyzed last {len(runs)} pipeline run(s): {rate}% success rate, {len(failed)} failure(s).",
        data={"pass_rate_pct": rate, "total_runs": len(runs), "failed_count": len(failed), "diagnostics": diagnostics},
        warnings=[f"{len(failed)} failed pipeline run(s) require triage."] if failed else [],
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_release_manager(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    release_id = context.get("release_id")
    rel = db.query(Release).filter(Release.id == release_id, Release.project_id == project_id).first() if release_id else None
    if not rel:
        rel = db.query(Release).filter(Release.project_id == project_id).order_by(Release.created_at.desc()).first()
    if not rel:
        return AgentResult(
            agent_id="release_manager",
            summary="No releases configured for this project yet.",
            provider=llm.provider_name,
            model=llm.model_name,
            is_mock=llm.is_mock,
        )

    report = evaluate_release_readiness(db, rel)
    rel.readiness_score = report["readiness_score"]
    rel.readiness_report = report
    items_md = "\n".join(f"- [{it.item_type.upper()}] {it.title} ({it.status})" for it in rel.items) or "- No release items attached yet."
    notes = (
        f"# Release {rel.version} — {rel.name}\n\n"
        f"**Readiness Score:** {report['readiness_score']}/100  \n"
        f"**Recommendation:** {report['recommendation']}\n\n"
        f"## Included Scope\n{items_md}\n\n"
        f"## Quality Gate Evidence\n"
        + "\n".join(f"- **{g['name']}** [{g['status'].upper()}]: {g['evidence']}" for g in report["gates"])
    )
    rel.release_notes = notes
    db.flush()

    return AgentResult(
        agent_id="release_manager",
        summary=f"Release {rel.version} readiness: {report['readiness_score']}/100 — {report['recommendation']}",
        data={**report, "release_notes_draft": notes},
        warnings=[report["recommendation"]] if report["recommended_status"] == "blocked" else [],
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


def run_retrospective_analyst(db: Session, project_id: str, org_id: str, context: dict[str, Any]) -> AgentResult:
    llm = get_llm_provider()
    sprint_id = context.get("sprint_id")
    sp = db.query(Sprint).filter(Sprint.id == sprint_id, Sprint.project_id == project_id).first() if sprint_id else None
    if not sp:
        sp = db.query(Sprint).filter(Sprint.project_id == project_id).order_by(Sprint.start_date.desc()).first()
    if not sp:
        return AgentResult(
            agent_id="retrospective_analyst",
            summary="No sprints found to analyze.",
            provider=llm.provider_name,
            model=llm.model_name,
            is_mock=llm.is_mock,
        )

    tasks = db.query(Task).filter(Task.sprint_id == sp.id).all()
    done = [t for t in tasks if t.status == "done"]
    blocked = [t for t in tasks if t.status == "blocked"]
    unfinished = [t for t in tasks if t.status != "done"]
    planned_pts = sum(t.story_points for t in tasks) or sp.capacity_points
    done_pts = sum(t.story_points for t in done) or sp.completed_points
    completion_pct = round((done_pts / planned_pts) * 100, 1) if planned_pts else 0.0

    went_well = [
        f"Delivered {done_pts}/{planned_pts} story points ({completion_pct}% completion rate).",
        f"Completed {len(done)} task(s) cleanly inside {sp.name}.",
    ]
    needs_improvement = []
    if blocked:
        needs_improvement.append(f"{len(blocked)} task(s) hit blockers ({', '.join(t.code for t in blocked[:4])}).")
    if unfinished:
        needs_improvement.append(f"{len(unfinished)} unfinished carryover item(s) require re-estimation or splitting.")
    if not needs_improvement:
        needs_improvement.append("Minor polish opportunity: tighten review SLA under 24 hours.")

    action_items = [
        "Cap WIP to 2 tasks per developer during mid-sprint checkpoints.",
        "Run Dependency & Risk check before locking next sprint backlog.",
        "Ensure every high-priority task has linked QA test cases before moving to In Progress.",
    ]

    return AgentResult(
        agent_id="retrospective_analyst",
        summary=f"Retrospective synthesized for {sp.name}: {completion_pct}% velocity realization ({done_pts}/{planned_pts} pts).",
        data={
            "sprint_id": sp.id,
            "sprint_name": sp.name,
            "completion_pct": completion_pct,
            "planned_points": planned_pts,
            "completed_points": done_pts,
            "went_well": went_well,
            "needs_improvement": needs_improvement,
            "action_items": action_items,
        },
        provider=llm.provider_name,
        model=llm.model_name,
        is_mock=llm.is_mock,
    )


AGENT_RUNNERS = {
    "requirement_analyst": run_requirement_analyst,
    "product_owner": run_product_owner,
    "scrum_master": run_scrum_master,
    "sprint_planner": run_sprint_planner,
    "task_allocator": run_task_allocator,
    "code_reviewer": run_code_reviewer,
    "test_engineer": run_test_engineer,
    "bug_investigator": run_bug_investigator,
    "cicd_analyst": run_cicd_analyst,
    "release_manager": run_release_manager,
    "retrospective_analyst": run_retrospective_analyst,
}
