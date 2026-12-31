"""Registry and metadata for all 11 specialized DevFlow AI agents."""

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class AgentDefinition:
    id: str
    name: str
    stage: str
    role: str
    description: str
    responsibilities: list[str]
    requires_approval_for_mutations: bool
    inputs: list[str]
    outputs: list[str]


AGENT_DEFINITIONS: list[AgentDefinition] = [
    AgentDefinition(
        id="requirement_analyst",
        name="Requirement Analyst",
        stage="Requirements",
        role="Extraction, classification, ambiguity & conflict detection",
        description="Analyzes uploaded requirement documents and raw specs to extract structured, testable requirements with transparent quality assessments.",
        responsibilities=[
            "Extract and classify requirements (functional, non-functional, business, technical, constraints)",
            "Generate measurable acceptance criteria and identify missing information",
            "Detect vague statements, unclear actors, and contradictions across requirements",
            "Assign transparent clarity/completeness/testability/consistency/feasibility assessments",
        ],
        requires_approval_for_mutations=True,
        inputs=["Project documents", "Manual requirement text", "Existing requirements"],
        outputs=["Structured requirements", "Ambiguity report", "Conflict list", "Quality rubric"],
    ),
    AgentDefinition(
        id="product_owner",
        name="Product Owner Agent",
        stage="Backlog",
        role="User stories, backlog prioritization & business value",
        description="Translates approved requirements into standard INVEST user stories with business value scores and testable acceptance criteria.",
        responsibilities=[
            "Analyze business objectives and stakeholder goals",
            "Generate 'As a / I want / So that' user stories linked to requirements",
            "Suggest backlog priorities and flag missing business value",
            "Review acceptance criteria completeness",
        ],
        requires_approval_for_mutations=True,
        inputs=["Approved requirements", "Project objectives"],
        outputs=["User stories", "Priority recommendations", "Value analysis"],
    ),
    AgentDefinition(
        id="scrum_master",
        name="Scrum Master Agent",
        stage="Sprint Execution",
        role="Sprint health, blockers & risk monitoring",
        description="Continuously checks active sprint health, surfaces blockers, detects planning anomalies, and recommends corrective actions.",
        responsibilities=[
            "Monitor active sprint burndown and task progression",
            "Identify blocked, stalled, or repeatedly delayed tasks",
            "Predict sprint delivery risks and dependency bottlenecks",
            "Suggest actionable facilitation steps",
        ],
        requires_approval_for_mutations=False,
        inputs=["Active sprint", "Tasks", "Dependencies", "Burndown snapshots"],
        outputs=["Health report", "Risk alerts", "Corrective actions"],
    ),
    AgentDefinition(
        id="sprint_planner",
        name="Sprint Planner Agent",
        stage="Sprint Planning",
        role="Capacity-aware sprint scope & estimation",
        description="Builds realistic, dependency-aware sprint plans from backlog items, team capacity, historical velocity, and story point estimates.",
        responsibilities=[
            "Calculate available team capacity and compare against historical velocity",
            "Order backlog items respecting priority and technical dependencies",
            "Explain why each recommended item fits or exceeds capacity",
            "Estimate story points with explicit uncertainty rationale",
        ],
        requires_approval_for_mutations=True,
        inputs=["Backlog stories/tasks", "Historical velocity", "Team capacity", "Dependencies"],
        outputs=["Recommended sprint backlog", "Capacity breakdown", "Exclusion rationale"],
    ),
    AgentDefinition(
        id="task_allocator",
        name="Task Allocation Agent",
        stage="Task Allocation",
        role="Skill & workload-balanced developer assignment",
        description="Matches tasks to developers based on required skills, current workload, availability, and past work without overloading individuals.",
        responsibilities=[
            "Analyze developer workloads and availability percentages",
            "Match required task skills against team profiles",
            "Flag overloaded developers and recommend rebalancing",
            "Submit proposed assignments for PM approval",
        ],
        requires_approval_for_mutations=True,
        inputs=["Sprint tasks", "Team member skills & capacity", "Current assignments"],
        outputs=["Assignment proposals", "Workload heatmap", "Overload warnings"],
    ),
    AgentDefinition(
        id="code_reviewer",
        name="Code Reviewer Agent",
        stage="Code Review",
        role="Static & heuristic PR review with risk classification",
        description="Reviews pull request diffs to surface potential bugs, security smells, and maintainability concerns. Distinguishes confirmed issues from potential concerns.",
        responsibilities=[
            "Analyze submitted diffs and changed file paths",
            "Flag security anti-patterns (SQL concatenation, hardcoded secrets, eval, unsafe YAML)",
            "Identify maintainability and missing test coverage concerns",
            "Clearly label findings as confirmed_issue vs potential_concern",
        ],
        requires_approval_for_mutations=False,
        inputs=["Pull request diff", "Linked task & acceptance criteria"],
        outputs=["Categorized review findings", "Suggested fixes", "Review disclaimer"],
    ),
    AgentDefinition(
        id="test_engineer",
        name="Test Engineer Agent",
        stage="Testing & QA",
        role="Test case generation & coverage gap analysis",
        description="Generates structured test scenarios, edge cases, and reviewable pytest/Playwright stubs mapped to requirements and acceptance criteria.",
        responsibilities=[
            "Map test cases directly to requirements and user stories",
            "Identify negative paths and boundary/edge cases",
            "Detect uncovered requirements in the traceability matrix",
            "Generate reviewable test code stubs without executing untrusted code",
        ],
        requires_approval_for_mutations=True,
        inputs=["Requirements", "User stories", "Existing test cases"],
        outputs=["Structured test cases", "Coverage gap list", "Reviewable test code"],
    ),
    AgentDefinition(
        id="bug_investigator",
        name="Bug Investigator Agent",
        stage="Bug Investigation",
        role="Log triage, suspected root cause & debugging steps",
        description="Examines bug reports, stack traces, and related artifacts to suggest suspected root causes and targeted debugging checklists.",
        responsibilities=[
            "Parse error messages, stack traces, and component mentions",
            "Retrieve related requirements and past bugs via project RAG",
            "Suggest ranked suspected root causes (explicitly marked unverified)",
            "Provide concrete debugging and regression-verification steps",
        ],
        requires_approval_for_mutations=False,
        inputs=["Bug report", "Error logs", "Project RAG context"],
        outputs=["Suspected root causes", "Affected components", "Debugging plan"],
    ),
    AgentDefinition(
        id="cicd_analyst",
        name="CI/CD Analyst Agent",
        stage="CI/CD",
        role="Pipeline health, failure analysis & remediation",
        description="Analyzes CI/CD pipeline runs, summarizes failed jobs, spots recurring failure patterns, and recommends remediation actions.",
        responsibilities=[
            "Summarize recent pipeline pass/fail trends and duration regressions",
            "Parse failed job log excerpts to pinpoint failure stages",
            "Identify recurring flaky or broken branches",
            "Suggest actionable remediation steps",
        ],
        requires_approval_for_mutations=False,
        inputs=["Pipeline runs", "Pipeline job logs"],
        outputs=["Failure diagnostics", "Recurring pattern report", "Fix suggestions"],
    ),
    AgentDefinition(
        id="release_manager",
        name="Release Manager Agent",
        stage="Release Management",
        role="Evidence-based readiness assessment & release notes",
        description="Evaluates release readiness strictly from recorded defects, test pass rates, and CI/CD runs, then drafts traceable release notes.",
        responsibilities=[
            "Verify zero unresolved critical defects before GO recommendation",
            "Check test pass percentages and latest pipeline statuses",
            "Produce transparent gate-by-gate evidence report",
            "Draft Markdown release notes from linked items",
        ],
        requires_approval_for_mutations=True,
        inputs=["Release record", "Test runs", "Open bugs", "CI/CD pipeline status"],
        outputs=["GO/CAUTION/BLOCK decision", "Evidence gate report", "Draft release notes"],
    ),
    AgentDefinition(
        id="retrospective_analyst",
        name="Retrospective Analyst Agent",
        stage="Retrospective",
        role="Sprint metrics synthesis & continuous improvement",
        description="Synthesizes actual sprint completion, velocity, blockers, and carryover work into actionable retrospective summaries.",
        responsibilities=[
            "Compare planned vs completed story points using real sprint records",
            "Surface recurring blockers and delayed tasks",
            "Draft Went Well / Needs Improvement / Action Items sections",
            "Recommend measurable process experiments for next sprint",
        ],
        requires_approval_for_mutations=False,
        inputs=["Sprint record", "Tasks", "Historical velocity", "Open defects"],
        outputs=["Retrospective summary", "Bottleneck insights", "Actionable improvements"],
    ),
]

AGENT_MAP: dict[str, AgentDefinition] = {a.id: a for a in AGENT_DEFINITIONS}


def list_agents_payload() -> list[dict]:
    return [asdict(a) for a in AGENT_DEFINITIONS]
