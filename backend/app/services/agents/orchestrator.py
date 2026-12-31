"""LangGraph-powered stateful multi-agent orchestrator with structured messaging & HITL approvals."""

from datetime import datetime, timezone
import time
from typing import Any, TypedDict

from langgraph.graph import StateGraph, END
from sqlalchemy.orm import Session

from app.core.ws import ws_manager
from app.models import (
    AgentExecution,
    AgentMessage,
    ApprovalRequest,
    Project,
    Requirement,
    TestCase,
    Task,
    User,
    UserStory,
)
from app.services.activity import create_notification, record_activity
from app.services.agents.implementations import AGENT_RUNNERS
from app.services.agents.registry import AGENT_MAP
from app.services.llm_provider import get_llm_provider
from app.services.rag_service import retrieve_context
from app.services.traceability_service import ensure_link


WORKFLOW_TEMPLATES: dict[str, list[str]] = {
    "requirements_to_backlog": ["requirement_analyst", "product_owner", "test_engineer"],
    "sprint_planning_suite": ["sprint_planner", "task_allocator", "scrum_master"],
    "quality_and_bug_triage": ["code_reviewer", "test_engineer", "bug_investigator"],
    "release_readiness_review": ["cicd_analyst", "release_manager", "retrospective_analyst"],
    "full_sdlc_audit": [
        "requirement_analyst",
        "scrum_master",
        "cicd_analyst",
        "release_manager",
    ],
}


class OrchestratorState(TypedDict):
    execution_id: str
    organization_id: str
    project_id: str
    workflow_name: str
    user_request: str
    selected_agents: list[str]
    current_index: int
    context: dict[str, Any]
    rag_context: list[dict[str, Any]]
    results: dict[str, Any]
    trace: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    status: str
    error: str | None


def route_agents_from_request(user_request: str, explicit_agents: list[str] | None = None, workflow_name: str | None = None) -> tuple[str, list[str]]:
    if explicit_agents:
        valid = [a for a in explicit_agents if a in AGENT_RUNNERS]
        if valid:
            return workflow_name or "custom_multi_agent", valid
    if workflow_name and workflow_name in WORKFLOW_TEMPLATES:
        return workflow_name, WORKFLOW_TEMPLATES[workflow_name]

    low = user_request.lower()
    picked: list[str] = []
    keyword_map = [
        ("requirement", "requirement_analyst"),
        ("ambigu", "requirement_analyst"),
        ("conflict", "requirement_analyst"),
        ("story", "product_owner"),
        ("stories", "product_owner"),
        ("backlog", "product_owner"),
        ("sprint plan", "sprint_planner"),
        ("capacity", "sprint_planner"),
        ("allocat", "task_allocator"),
        ("assign", "task_allocator"),
        ("blocker", "scrum_master"),
        ("health", "scrum_master"),
        ("risk", "scrum_master"),
        ("review", "code_reviewer"),
        ("pull request", "code_reviewer"),
        ("diff", "code_reviewer"),
        ("test", "test_engineer"),
        ("coverage", "test_engineer"),
        ("bug", "bug_investigator"),
        ("crash", "bug_investigator"),
        ("error", "bug_investigator"),
        ("pipeline", "cicd_analyst"),
        ("ci/cd", "cicd_analyst"),
        ("build", "cicd_analyst"),
        ("release", "release_manager"),
        ("ship", "release_manager"),
        ("retro", "retrospective_analyst"),
    ]
    for kw, agent_id in keyword_map:
        if kw in low and agent_id not in picked:
            picked.append(agent_id)
    if not picked:
        return "full_sdlc_audit", WORKFLOW_TEMPLATES["full_sdlc_audit"]
    return "intelligent_routed", picked


def _record_message(
    db: Session,
    execution_id: str,
    project_id: str,
    source_agent: str,
    target_agent: str,
    message_type: str,
    payload: dict[str, Any],
    related_artifact_id: str | None = None,
) -> None:
    db.add(
        AgentMessage(
            execution_id=execution_id,
            project_id=project_id,
            source_agent=source_agent,
            target_agent=target_agent,
            message_type=message_type,
            related_artifact_id=related_artifact_id,
            payload=payload,
        )
    )
    db.flush()


def execute_workflow(
    db: Session,
    *,
    project: Project,
    user: User,
    user_request: str,
    workflow_name: str | None = None,
    explicit_agents: list[str] | None = None,
    context: dict[str, Any] | None = None,
) -> AgentExecution:
    """Run the explicit LangGraph StateGraph orchestrator and persist full audit trace."""
    t0 = time.perf_counter()
    resolved_wf, selected_agents = route_agents_from_request(
        user_request, explicit_agents=explicit_agents, workflow_name=workflow_name
    )
    llm = get_llm_provider()

    execution = AgentExecution(
        organization_id=project.organization_id,
        project_id=project.id,
        workflow_name=resolved_wf,
        user_request=user_request,
        triggered_by_id=user.id,
        agents_invoked=selected_agents,
        status="running",
        provider_used=llm.provider_name,
        is_mock=llm.is_mock,
        model_name=llm.model_name,
    )
    db.add(execution)
    db.flush()

    def retrieve_node(state: OrchestratorState) -> OrchestratorState:
        hits = retrieve_context(db, state["project_id"], state["user_request"], top_k=5)
        _record_message(
            db,
            state["execution_id"],
            state["project_id"],
            source_agent="orchestrator",
            target_agent="rag_pipeline",
            message_type="context_retrieved",
            payload={"chunks_found": len(hits), "refs": [h["source_ref"] for h in hits]},
        )
        trace = list(state["trace"])
        trace.append({
            "step": "retrieve_context",
            "status": "completed",
            "detail": f"Retrieved {len(hits)} project-scoped RAG chunk(s).",
        })
        return {**state, "rag_context": hits, "trace": trace}

    def execute_agent_node(state: OrchestratorState) -> OrchestratorState:
        idx = state["current_index"]
        agent_id = state["selected_agents"][idx]
        runner = AGENT_RUNNERS[agent_id]
        prev_agent = state["selected_agents"][idx - 1] if idx > 0 else "orchestrator"

        _record_message(
            db,
            state["execution_id"],
            state["project_id"],
            source_agent=prev_agent,
            target_agent=agent_id,
            message_type="task_delegation",
            payload={"user_request": state["user_request"], "shared_context_keys": list(state["results"].keys())},
        )

        merged_ctx = {**state["context"], "prior_results": state["results"], "rag_context": state["rag_context"]}
        res = runner(db, state["project_id"], state["organization_id"], merged_ctx)

        _record_message(
            db,
            state["execution_id"],
            state["project_id"],
            source_agent=agent_id,
            target_agent="orchestrator",
            message_type="agent_output",
            payload={"summary": res.summary, "warnings": res.warnings, "requires_approval": res.requires_approval},
        )

        results = dict(state["results"])
        results[agent_id] = res.model_dump()

        pending = list(state["pending_approvals"])
        if res.requires_approval and res.approval_proposal:
            prop = res.approval_proposal
            approval = ApprovalRequest(
                execution_id=state["execution_id"],
                project_id=state["project_id"],
                agent_name=AGENT_MAP[agent_id].name,
                action_type=prop["action_type"],
                title=prop["title"],
                description=prop["description"],
                proposed_changes=prop["proposed_changes"],
                status="pending",
            )
            db.add(approval)
            db.flush()
            pending.append({"id": approval.id, "agent": agent_id, "title": approval.title})

        trace = list(state["trace"])
        trace.append({
            "step": f"agent:{agent_id}",
            "agent_name": AGENT_MAP[agent_id].name,
            "status": "awaiting_approval" if res.requires_approval else "completed",
            "detail": res.summary,
        })
        return {
            **state,
            "current_index": idx + 1,
            "results": results,
            "pending_approvals": pending,
            "trace": trace,
        }

    def should_continue(state: OrchestratorState) -> str:
        if state["current_index"] < len(state["selected_agents"]):
            return "next_agent"
        return "consolidate"

    def consolidate_node(state: OrchestratorState) -> OrchestratorState:
        final_status = "awaiting_approval" if state["pending_approvals"] else "completed"
        _record_message(
            db,
            state["execution_id"],
            state["project_id"],
            source_agent="orchestrator",
            target_agent="human_supervisor",
            message_type="execution_consolidated",
            payload={"status": final_status, "agents_completed": state["selected_agents"], "pending_approvals": len(state["pending_approvals"])},
        )
        trace = list(state["trace"])
        trace.append({
            "step": "consolidate",
            "status": final_status,
            "detail": (
                f"Consolidated {len(state['selected_agents'])} agent output(s). "
                + (f"{len(state['pending_approvals'])} human approval gate(s) pending." if state["pending_approvals"] else "Ready for review.")
            ),
        })
        return {**state, "status": final_status, "trace": trace}

    graph = StateGraph(OrchestratorState)
    graph.add_node("retrieve_context", retrieve_node)
    graph.add_node("run_agent", execute_agent_node)
    graph.add_node("consolidate", consolidate_node)
    graph.set_entry_point("retrieve_context")
    graph.add_edge("retrieve_context", "run_agent")
    graph.add_conditional_edges("run_agent", should_continue, {"next_agent": "run_agent", "consolidate": "consolidate"})
    graph.add_edge("consolidate", END)
    compiled = graph.compile()

    initial_state: OrchestratorState = {
        "execution_id": execution.id,
        "organization_id": project.organization_id,
        "project_id": project.id,
        "workflow_name": resolved_wf,
        "user_request": user_request,
        "selected_agents": selected_agents,
        "current_index": 0,
        "context": context or {},
        "rag_context": [],
        "results": {},
        "trace": [],
        "pending_approvals": [],
        "status": "running",
        "error": None,
    }

    try:
        final_state = compiled.invoke(initial_state)
        execution.status = final_state["status"]
        execution.consolidated_result = {
            "agents": final_state["results"],
            "rag_chunks": final_state["rag_context"],
            "pending_approvals": final_state["pending_approvals"],
        }
        execution.execution_trace = final_state["trace"]
        execution.completed_at = datetime.now(timezone.utc)
    except Exception as exc:
        execution.status = "failed"
        execution.error_message = str(exc)
        execution.completed_at = datetime.now(timezone.utc)

    execution.duration_ms = int((time.perf_counter() - t0) * 1000)
    db.flush()

    record_activity(
        db,
        organization_id=project.organization_id,
        project_id=project.id,
        actor=user,
        action="ai.workflow_executed",
        entity_type="agent_execution",
        entity_id=execution.id,
        summary=f"Executed AI workflow '{resolved_wf}' ({', '.join(selected_agents)}) — {execution.status}",
    )

    if execution.status == "awaiting_approval":
        create_notification(
            db,
            organization_id=project.organization_id,
            project_id=project.id,
            title="AI Action Awaiting Approval",
            message=f"Workflow '{resolved_wf}' proposed changes requiring human sign-off.",
            severity="warning",
            link="/ai-center",
        )

    ws_manager.broadcast_sync(
        f"project:{project.id}",
        "ai.execution_updated",
        {"execution_id": execution.id, "status": execution.status, "workflow": resolved_wf},
    )
    return execution


def apply_approved_request(db: Session, approval: ApprovalRequest, reviewer: User) -> dict[str, Any]:
    """Execute the approved AI proposal against project records and record traceability links."""
    pid = approval.project_id
    changes = approval.proposed_changes or {}
    applied: dict[str, Any] = {"action_type": approval.action_type, "created": 0, "updated": 0}

    if approval.action_type == "create_requirements":
        existing_count = db.query(Requirement).filter(Requirement.project_id == pid).count()
        for idx, item in enumerate(changes.get("requirements", []), start=1):
            code = f"REQ-{existing_count + idx:03d}"
            req = Requirement(
                project_id=pid,
                code=code,
                title=item["title"][:240],
                description=item["description"],
                category=item.get("category", "functional"),
                priority=item.get("priority", "medium"),
                status="in_review",
                acceptance_criteria=item.get("acceptance_criteria", []),
                quality_assessment=item.get("quality_rubric", {}),
                ambiguities=[{"term": "review", "issue": a, "suggestion": "Refine wording."} for a in item.get("ambiguities", [])],
                created_by_id=reviewer.id,
            )
            db.add(req)
            applied["created"] += 1

    elif approval.action_type == "create_user_stories":
        existing_count = db.query(UserStory).filter(UserStory.project_id == pid).count()
        for idx, item in enumerate(changes.get("stories", []), start=1):
            code = f"US-{existing_count + idx:03d}"
            story = UserStory(
                project_id=pid,
                requirement_id=item.get("requirement_id"),
                code=code,
                title=item["title"][:240],
                description=f"As a {item['as_a']}, I want {item['i_want']}, so that {item['so_that']}.",
                as_a=item["as_a"],
                i_want=item["i_want"],
                so_that=item["so_that"],
                business_value=item.get("business_value", 60),
                story_points=item.get("story_points", 3),
                priority=item.get("priority", "medium"),
                acceptance_criteria=item.get("acceptance_criteria", []),
                status="backlog",
            )
            db.add(story)
            db.flush()
            if story.requirement_id:
                ensure_link(db, pid, "requirement", story.requirement_id, "user_story", story.id, "derives")
            applied["created"] += 1

    elif approval.action_type == "assign_tasks":
        for item in changes.get("assignments", []):
            task = db.query(Task).filter(Task.id == item["task_id"], Task.project_id == pid).first()
            if task:
                task.assignee_id = item["recommended_assignee_id"]
                applied["updated"] += 1

    elif approval.action_type == "create_test_cases":
        existing_count = db.query(TestCase).filter(TestCase.project_id == pid).count()
        for idx, item in enumerate(changes.get("test_cases", []), start=1):
            code = f"TC-{existing_count + idx:03d}"
            tc = TestCase(
                project_id=pid,
                requirement_id=item.get("requirement_id"),
                code=code,
                title=item["title"][:240],
                test_type=item.get("test_type", "functional"),
                priority=item.get("priority", "medium"),
                steps=item.get("steps", []),
                expected_result=item.get("expected_result", ""),
                automated_code=item.get("automated_code"),
                last_status="not_run",
            )
            db.add(tc)
            db.flush()
            if tc.requirement_id:
                ensure_link(db, pid, "requirement", tc.requirement_id, "test_case", tc.id, "verified_by")
            applied["created"] += 1

    db.flush()
    return applied
