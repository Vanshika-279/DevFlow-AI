import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Bot,
  CheckCircle2,
  MessageSquare,
  Play,
  Search,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";

import { apiFetch } from "@/lib/api";
import { formatRelativeTime } from "@/lib/utils";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  Input,
  PageHeader,
  Select,
  StatusPill,
  Textarea,
} from "@/components/ui/primitives";

function AgentNode({ data }: { data: any }) {
  return (
    <div className="min-w-[165px] rounded-lg border border-border bg-card px-3 py-2 shadow-card">
      <Handle type="target" position={Position.Left} className="!bg-primary" />
      <div className="text-[10px] font-semibold uppercase tracking-wide text-primary">{data.stage}</div>
      <div className="mt-0.5 text-xs font-semibold text-foreground">{data.label}</div>
      {data.status && (
        <div className="mt-1">
          <StatusPill status={data.status} />
        </div>
      )}
      <Handle type="source" position={Position.Right} className="!bg-primary" />
    </div>
  );
}

const nodeTypes = { agentNode: AgentNode };

export function AICenterPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();

  const [tab, setTab] = useState<"orchestrator" | "agents" | "approvals" | "rag">("orchestrator");
  const [prompt, setPrompt] = useState("Analyze requirements, generate user stories, and prepare test cases");
  const [workflowName, setWorkflowName] = useState("requirements_to_backlog");
  const [selectedExecId, setSelectedExecId] = useState<string | null>(null);
  const [ragQuery, setRagQuery] = useState("idempotency Redis inventory lock");
  const [ragHits, setRagHits] = useState<any[]>([]);

  const { data: aiStatus } = useQuery({ queryKey: ["ai-status"], queryFn: () => apiFetch<any>("/ai/status") });
  const { data: catalog } = useQuery({ queryKey: ["ai-agents"], queryFn: () => apiFetch<any>("/ai/agents") });
  const { data: executions = [] } = useQuery({
    queryKey: ["ai-executions", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/ai/executions?project_id=${activeProjectId}`),
    enabled: !!activeProjectId,
  });
  const { data: execDetail } = useQuery({
    queryKey: ["ai-execution-detail", selectedExecId],
    queryFn: () => apiFetch<any>(`/ai/executions/${selectedExecId}`),
    enabled: !!selectedExecId,
  });
  const { data: approvals = [] } = useQuery({
    queryKey: ["ai-approvals", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/ai/approvals?project_id=${activeProjectId}`),
    enabled: !!activeProjectId,
  });

  const runMut = useMutation({
    mutationFn: () =>
      apiFetch<any>("/ai/orchestrate", {
        method: "POST",
        body: JSON.stringify({
          project_id: activeProjectId,
          user_request: prompt,
          workflow_name: workflowName || null,
        }),
      }),
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ["ai-executions", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["ai-approvals", activeProjectId] });
      setSelectedExecId(created.id);
    },
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "approved" | "rejected" }) =>
      apiFetch(`/ai/approvals/${id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, review_note: `Reviewed in AI Control Center (${decision}).` }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ai-approvals", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["ai-executions", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["requirements", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["stories", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["tasks", activeProjectId] });
    },
  });

  const ragMut = useMutation({
    mutationFn: () =>
      apiFetch<any>("/ai/rag/search", {
        method: "POST",
        body: JSON.stringify({ project_id: activeProjectId, query: ragQuery, top_k: 5 }),
      }),
    onSuccess: (res) => setRagHits(res.results || []),
  });

  const pendingCount = approvals.filter((a: any) => a.status === "pending").length;

  // React Flow LangGraph visualization for the selected workflow
  const { nodes, edges } = useMemo(() => {
    const wfAgents: string[] =
      catalog?.workflows?.find((w: any) => w.id === workflowName)?.agents || [
        "requirement_analyst",
        "product_owner",
        "test_engineer",
      ];
    const n: Node[] = [
      {
        id: "start",
        type: "agentNode",
        position: { x: 20, y: 80 },
        data: { stage: "Entry", label: "LangGraph Router", status: "active" },
      },
      {
        id: "rag",
        type: "agentNode",
        position: { x: 230, y: 80 },
        data: { stage: "Context", label: "Project RAG Retriever", status: "completed" },
      },
      ...wfAgents.map((aid, idx) => ({
        id: aid,
        type: "agentNode",
        position: { x: 450 + idx * 210, y: 80 },
        data: {
          stage: `Agent ${idx + 1}`,
          label: catalog?.agents?.find((a: any) => a.id === aid)?.name || aid,
          status: execDetail?.agents_invoked?.includes(aid) ? execDetail.status : undefined,
        },
      })),
      {
        id: "gate",
        type: "agentNode",
        position: { x: 450 + wfAgents.length * 210, y: 80 },
        data: { stage: "HITL Gate", label: "Human Supervisor Approval", status: pendingCount > 0 ? "awaiting_approval" : "ready" },
      },
    ];
    const chain = ["start", "rag", ...wfAgents, "gate"];
    const e: Edge[] = chain.slice(0, -1).map((id, i) => ({
      id: `${id}-${chain[i + 1]}`,
      source: id,
      target: chain[i + 1],
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed, color: "#2563EB" },
      style: { stroke: "#2563EB", strokeWidth: 2 },
    }));
    return { nodes: n, edges: e };
  }, [catalog, workflowName, execDetail, pendingCount]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Multi-Agent AI Control Center"
        subtitle="LangGraph stateful orchestrator coordinating 11 specialized SDLC agents with structured messages, isolated project RAG, and human approvals."
        actions={
          aiStatus && (
            <Badge tone={aiStatus.is_mock ? "warning" : "success"}>
              <Sparkles className="h-3 w-3" />
              {aiStatus.is_mock ? "MOCK AI PROVIDER (Set GEMINI_API_KEY)" : `LIVE: ${aiStatus.model}`}
            </Badge>
          )
        }
      />

      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-2">
        <Button size="sm" variant={tab === "orchestrator" ? "default" : "ghost"} onClick={() => setTab("orchestrator")}>
          LangGraph Orchestrator
        </Button>
        <Button size="sm" variant={tab === "agents" ? "default" : "ghost"} onClick={() => setTab("agents")}>
          11 Specialized Agents
        </Button>
        <Button size="sm" variant={tab === "approvals" ? "default" : "ghost"} onClick={() => setTab("approvals")}>
          Approval Queue {pendingCount > 0 && <span className="ml-1 rounded-full bg-amber-500 px-1.5 text-[10px] text-white">{pendingCount}</span>}
        </Button>
        <Button size="sm" variant={tab === "rag" ? "default" : "ghost"} onClick={() => setTab("rag")}>
          Project RAG Explorer
        </Button>
      </div>

      {tab === "orchestrator" && (
        <div className="space-y-4">
          {/* Interactive React Flow LangGraph Canvas */}
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
              <span className="text-xs font-semibold">Live Orchestration State Graph (React Flow)</span>
              <span className="text-[11px] text-muted-foreground">Scoped strictly to active project</span>
            </div>
            <div className="h-[240px] w-full bg-background/50">
              <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView proOptions={{ hideAttribution: true }}>
                <Background gap={16} size={1} color="hsl(var(--border))" />
                <Controls showInteractive={false} />
              </ReactFlow>
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2 space-y-3">
              <h3 className="text-sm font-semibold">Launch Multi-Agent Workflow</h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <label className="text-xs font-medium">Workflow Template</label>
                  <Select value={workflowName} onChange={(e) => setWorkflowName(e.target.value)}>
                    <option value="">Auto-route from prompt</option>
                    {(catalog?.workflows || []).map((w: any) => (
                      <option key={w.id} value={w.id}>
                        {w.label}
                      </option>
                    ))}
                  </Select>
                </div>
              </div>
              <Textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Describe the SDLC goal for the agent team..." />
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">
                  Critical mutations pause at Human Approval Queue.
                </span>
                <Button onClick={() => runMut.mutate()} disabled={runMut.isPending}>
                  <Play className="h-3.5 w-3.5" /> {runMut.isPending ? "Executing..." : "Run Orchestrator"}
                </Button>
              </div>
            </Card>

            <Card className="p-4 space-y-2.5 max-h-[300px] overflow-y-auto">
              <h3 className="text-sm font-semibold">Execution History</h3>
              {executions.map((ex: any) => (
                <button
                  key={ex.id}
                  onClick={() => setSelectedExecId(ex.id)}
                  className={`w-full rounded-md border p-2.5 text-left text-xs transition-colors ${
                    selectedExecId === ex.id ? "border-primary bg-accent/50" : "border-border hover:bg-muted"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold truncate">{ex.workflow_name}</span>
                    <StatusPill status={ex.status} />
                  </div>
                  <div className="mt-1 truncate text-[11px] text-muted-foreground">{ex.user_request}</div>
                  <div className="mt-1 flex items-center justify-between text-[10px] text-muted-foreground">
                    <span>{ex.duration_ms}ms · {ex.is_mock ? "Mock AI" : ex.provider_used}</span>
                    <span>{formatRelativeTime(ex.created_at)}</span>
                  </div>
                </button>
              ))}
            </Card>
          </div>

          {execDetail && (
            <Card className="p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">Execution Trace & Inter-Agent Messages</h3>
                  <p className="text-xs text-muted-foreground font-mono">
                    ID: {execDetail.id} · Model: {execDetail.model_name}
                  </p>
                </div>
                <StatusPill status={execDetail.status} />
              </div>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="space-y-2">
                  <div className="text-xs font-semibold">StateGraph Steps</div>
                  {(execDetail.execution_trace || []).map((st: any, idx: number) => (
                    <div key={idx} className="rounded-md border border-border p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">{st.agent_name || st.step}</span>
                        <StatusPill status={st.status} />
                      </div>
                      <p className="mt-1 text-[11px] text-muted-foreground">{st.detail}</p>
                    </div>
                  ))}
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-semibold flex items-center gap-1.5">
                    <MessageSquare className="h-3.5 w-3.5 text-primary" /> Structured Agent Messages ({execDetail.messages?.length || 0})
                  </div>
                  <div className="max-h-72 overflow-y-auto space-y-2">
                    {(execDetail.messages || []).map((m: any) => (
                      <div key={m.id} className="rounded-md border border-border bg-muted/30 p-2.5 text-[11px]">
                        <div className="flex items-center justify-between font-mono">
                          <span className="font-semibold text-primary">
                            {m.source_agent} → {m.target_agent}
                          </span>
                          <Badge tone="neutral">{m.message_type}</Badge>
                        </div>
                        <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap font-mono text-[10px] text-muted-foreground">
                          {JSON.stringify(m.payload, null, 2)}
                        </pre>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </Card>
          )}
        </div>
      )}

      {tab === "agents" && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {(catalog?.agents || []).map((a: any) => (
            <Card key={a.id} className="p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-primary" />
                    <span className="text-sm font-semibold">{a.name}</span>
                  </div>
                  <Badge tone="info">{a.stage}</Badge>
                </div>
                <p className="mt-2 text-xs text-muted-foreground leading-relaxed">{a.description}</p>
                <ul className="mt-3 space-y-1 text-[11px] text-foreground/90">
                  {a.responsibilities.map((r: string, i: number) => (
                    <li key={i}>• {r}</li>
                  ))}
                </ul>
              </div>
              <div className="mt-3 flex items-center justify-between border-t border-border pt-2.5 text-[10px]">
                <span className="text-muted-foreground">
                  {a.requires_approval_for_mutations ? "Requires HITL approval" : "Read-only / advisory"}
                </span>
                <button
                  onClick={() => {
                    setTab("orchestrator");
                    setWorkflowName("");
                    setPrompt(`Invoke ${a.name} to analyze this project.`);
                  }}
                  className="font-semibold text-primary hover:underline"
                >
                  Run →
                </button>
              </div>
            </Card>
          ))}
        </div>
      )}

      {tab === "approvals" && (
        <div className="space-y-3">
          {approvals.length === 0 && (
            <Card className="p-8 text-center text-xs text-muted-foreground">
              No AI approval requests yet. Run a mutating workflow (e.g., Requirements to Backlog) to test HITL gates.
            </Card>
          )}
          {approvals.map((ap: any) => (
            <Card key={ap.id} className="p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="space-y-1 flex-1">
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="h-4 w-4 text-amber-600" />
                    <span className="text-sm font-semibold">{ap.title}</span>
                    <StatusPill status={ap.status} />
                  </div>
                  <p className="text-xs text-muted-foreground">
                    <strong>{ap.agent_name}</strong> · {ap.description}
                  </p>
                  <pre className="mt-2 max-h-40 overflow-auto rounded bg-muted/60 p-2.5 font-mono text-[10px]">
                    {JSON.stringify(ap.proposed_changes, null, 2)}
                  </pre>
                </div>
                {ap.status === "pending" && (
                  <div className="flex shrink-0 items-center gap-2">
                    <Button size="sm" variant="outline" onClick={() => decideMut.mutate({ id: ap.id, decision: "rejected" })}>
                      <XCircle className="h-3.5 w-3.5 text-rose-600" /> Reject
                    </Button>
                    <Button size="sm" onClick={() => decideMut.mutate({ id: ap.id, decision: "approved" })}>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve & Apply
                    </Button>
                  </div>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      {tab === "rag" && (
        <Card className="p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold">Project-Scoped RAG Context Retrieval</h3>
            <p className="text-xs text-muted-foreground">
              Verify vector/cosine similarity search strictly isolated within the active project boundary.
            </p>
          </div>
          <div className="flex gap-2">
            <Input value={ragQuery} onChange={(e) => setRagQuery(e.target.value)} placeholder="Search requirements, specs, and bug logs..." />
            <Button onClick={() => ragMut.mutate()}>
              <Search className="h-4 w-4" /> Retrieve
            </Button>
          </div>
          <div className="space-y-2">
            {ragHits.map((h: any) => (
              <div key={h.id} className="rounded-md border border-border p-3 text-xs">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Badge tone="info">{h.source_type}</Badge>
                    <span className="font-mono font-semibold">{h.source_ref}</span>
                  </div>
                  <span className="font-mono text-[11px] text-emerald-700">score: {h.score}</span>
                </div>
                <p className="mt-1.5 text-[11px] text-muted-foreground whitespace-pre-wrap">{h.content}</p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
