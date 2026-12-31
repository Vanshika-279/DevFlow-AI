import React, { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileUp, GitCompare, Plus, Sparkles } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  Input,
  Modal,
  PageHeader,
  Select,
  StatusPill,
  Textarea,
} from "@/components/ui/primitives";

export function RequirementsPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const fileRef = useRef<HTMLInputElement>(null);

  const [categoryFilter, setCategoryFilter] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [impactData, setImpactData] = useState<any>(null);
  const [uploadResult, setUploadResult] = useState<any>(null);
  const [form, setForm] = useState({
    title: "",
    description: "",
    category: "functional",
    priority: "high",
    acceptance_criteria: "",
  });

  const { data: reqs = [] } = useQuery({
    queryKey: ["requirements", activeProjectId, categoryFilter],
    queryFn: () =>
      apiFetch<any[]>(
        `/projects/${activeProjectId}/requirements${categoryFilter ? `?category=${categoryFilter}` : ""}`
      ),
    enabled: !!activeProjectId,
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/requirements`, {
        method: "POST",
        body: JSON.stringify({
          ...form,
          acceptance_criteria: form.acceptance_criteria.split("\n").map((s) => s.trim()).filter(Boolean),
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["requirements", activeProjectId] });
      setCreateOpen(false);
      setForm({ title: "", description: "", category: "functional", priority: "high", acceptance_criteria: "" });
    },
  });

  const approveMut = useMutation({
    mutationFn: (reqId: string) =>
      apiFetch(`/projects/${activeProjectId}/requirements/${reqId}/approve`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["requirements", activeProjectId] }),
  });

  const auditMut = useMutation({
    mutationFn: () => apiFetch(`/projects/${activeProjectId}/requirements/audit`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["requirements", activeProjectId] }),
  });

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !activeProjectId) return;
    const fd = new FormData();
    fd.append("file", file);
    const res = await apiFetch(`/projects/${activeProjectId}/requirements/upload-document`, {
      method: "POST",
      body: fd,
    });
    setUploadResult(res);
    qc.invalidateQueries({ queryKey: ["requirements", activeProjectId] });
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Requirements Engineering"
        subtitle="Manage versioned requirements, upload PDF/DOCX/TXT specs, detect ambiguities & conflicts, and inspect change impact."
        actions={
          <>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.md" className="hidden" onChange={handleUpload} />
            <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}>
              <FileUp className="h-3.5 w-3.5" /> Upload Spec (PDF/DOCX/TXT)
            </Button>
            <Button variant="outline" size="sm" onClick={() => auditMut.mutate()} disabled={auditMut.isPending}>
              <Sparkles className="h-3.5 w-3.5" /> {auditMut.isPending ? "Auditing..." : "Run AI Quality Audit"}
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" /> New Requirement
            </Button>
          </>
        }
      />

      {uploadResult && (
        <Card className="border-emerald-200 bg-emerald-50/50 p-4 dark:border-emerald-900 dark:bg-emerald-950/30">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold">
              Extracted & Indexed: {uploadResult.filename} ({uploadResult.chunks_indexed} RAG chunks)
            </div>
            <button onClick={() => setUploadResult(null)} className="text-xs text-muted-foreground hover:underline">
              Dismiss
            </button>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">{uploadResult.analysis?.summary}</p>
        </Card>
      )}

      <div className="flex items-center gap-2">
        {["", "functional", "non_functional", "business", "technical", "constraint"].map((cat) => (
          <Button
            key={cat || "all"}
            size="sm"
            variant={categoryFilter === cat ? "default" : "outline"}
            onClick={() => setCategoryFilter(cat)}
            className="capitalize"
          >
            {cat ? cat.replace("_", " ") : "All"}
          </Button>
        ))}
      </div>

      <div className="space-y-3">
        {reqs.map((r: any) => (
          <Card key={r.id} className="p-4">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
              <div className="space-y-2 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-semibold">{r.code}</span>
                  <span className="text-[11px] font-mono text-muted-foreground">v{r.version}</span>
                  <Badge tone="neutral">{r.category.replace("_", " ")}</Badge>
                  <StatusPill status={r.priority} />
                  <StatusPill status={r.status} />
                  {r.ambiguities?.length > 0 && (
                    <Badge tone="warning">
                      <AlertTriangle className="h-3 w-3" /> {r.ambiguities.length} ambiguity
                    </Badge>
                  )}
                  {r.conflicts?.length > 0 && (
                    <Badge tone="danger">
                      <AlertTriangle className="h-3 w-3" /> {r.conflicts.length} conflict
                    </Badge>
                  )}
                </div>
                <h3 className="text-sm font-semibold">{r.title}</h3>
                <p className="text-xs leading-relaxed text-muted-foreground">{r.description}</p>

                {r.acceptance_criteria?.length > 0 && (
                  <div className="pt-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">Acceptance Criteria</div>
                    <ul className="mt-1 space-y-1 text-xs">
                      {r.acceptance_criteria.map((ac: string, idx: number) => (
                        <li key={idx} className="flex items-start gap-1.5">
                          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                          <span>{ac}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {r.ambiguities?.length > 0 && (
                  <div className="rounded-md border border-amber-200 bg-amber-50/70 p-2.5 text-xs dark:border-amber-900/60 dark:bg-amber-950/30">
                    <div className="font-semibold text-amber-800 dark:text-amber-300">Ambiguity Detection Findings</div>
                    {r.ambiguities.map((a: any, i: number) => (
                      <div key={i} className="mt-1 text-[11px] text-amber-900/90 dark:text-amber-200">
                        • <strong>{a.term}:</strong> {a.issue} — <em>{a.suggestion}</em>
                      </div>
                    ))}
                  </div>
                )}

                {r.conflicts?.length > 0 && (
                  <div className="rounded-md border border-rose-200 bg-rose-50/70 p-2.5 text-xs dark:border-rose-900/60 dark:bg-rose-950/30">
                    <div className="font-semibold text-rose-800 dark:text-rose-300">Conflict Detection</div>
                    {r.conflicts.map((c: any, i: number) => (
                      <div key={i} className="mt-1 text-[11px] text-rose-900/90 dark:text-rose-200">
                        • <strong>{c.req_a} ↔ {c.req_b}:</strong> {c.reason} ({c.recommendation})
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    const data = await apiFetch(`/projects/${activeProjectId}/requirements/${r.id}/impact`);
                    setImpactData(data);
                  }}
                >
                  <GitCompare className="h-3.5 w-3.5" /> Impact
                </Button>
                {r.status !== "approved" && (
                  <Button size="sm" onClick={() => approveMut.mutate(r.id)}>
                    Approve
                  </Button>
                )}
              </div>
            </div>

            {r.quality_assessment && Object.keys(r.quality_assessment).length > 0 && (
              <div className="mt-3 grid grid-cols-1 gap-2 border-t border-border pt-3 sm:grid-cols-2 lg:grid-cols-5">
                {Object.entries(r.quality_assessment).map(([k, v]: [string, any]) => (
                  <div key={k} className="rounded bg-muted/60 p-2">
                    <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{k}</div>
                    <div className="mt-0.5 text-[11px] leading-snug">{String(v)}</div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        ))}
      </div>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Requirement">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3.5"
        >
          <div className="space-y-1">
            <label className="text-xs font-medium">Title</label>
            <Input required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="OAuth2 SSO Login" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium">Category</label>
              <Select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                <option value="functional">Functional</option>
                <option value="non_functional">Non-Functional</option>
                <option value="business">Business</option>
                <option value="technical">Technical</option>
                <option value="constraint">Constraint</option>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium">Priority</label>
              <Select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </Select>
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">Description</label>
            <Textarea required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="The system shall..." />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">Acceptance Criteria (one per line)</label>
            <Textarea value={form.acceptance_criteria} onChange={(e) => setForm({ ...form, acceptance_criteria: e.target.value })} placeholder="Given valid token, return 200 OK..." />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button type="submit">Save Requirement</Button>
          </div>
        </form>
      </Modal>

      <Modal open={!!impactData} onClose={() => setImpactData(null)} title={`Change Impact Analysis — ${impactData?.requirement_code}`} maxWidth="max-w-xl">
        {impactData && (
          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-medium">{impactData.requirement_title} (v{impactData.version})</span>
              <StatusPill status={impactData.risk_level} />
            </div>
            <div className="grid grid-cols-3 gap-2">
              {[
                ["User Stories", impactData.affected_user_stories.length],
                ["Tasks", impactData.affected_tasks.length],
                ["Sprints", impactData.affected_sprints.length],
                ["Test Cases", impactData.affected_test_cases.length],
                ["Defects", impactData.affected_defects.length],
                ["Releases", impactData.affected_releases.length],
              ].map(([label, count]) => (
                <div key={String(label)} className="rounded-md border border-border p-2.5 text-center">
                  <div className="text-lg font-semibold tabular-nums">{count}</div>
                  <div className="text-[11px] text-muted-foreground">{label}</div>
                </div>
              ))}
            </div>
            <div className="rounded-md bg-muted/60 p-3 space-y-1">
              <div className="font-semibold">Recommended Review Actions</div>
              {impactData.recommendations.map((rec: string, i: number) => (
                <div key={i}>• {rec}</div>
              ))}
            </div>
            <p className="text-[11px] italic text-muted-foreground">{impactData.note}</p>
          </div>
        )}
      </Modal>
    </div>
  );
}
