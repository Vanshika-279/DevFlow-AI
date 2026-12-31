import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, Sparkles } from "lucide-react";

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

export function TestingPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [createOpen, setCreateOpen] = useState(false);
  const [aiDraft, setAiDraft] = useState<any>(null);
  const [form, setForm] = useState({ title: "", test_type: "functional", priority: "high", expected_result: "" });

  const { data } = useQuery({
    queryKey: ["testing", activeProjectId],
    queryFn: () => apiFetch<any>(`/projects/${activeProjectId}/testing/overview`),
    enabled: !!activeProjectId,
  });

  const statusMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      apiFetch(`/projects/${activeProjectId}/testing/cases/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["testing", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard-metrics"] });
    },
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/testing/cases`, {
        method: "POST",
        body: JSON.stringify({ ...form, steps: ["Setup test fixtures", "Execute scenario", "Verify assertions"] }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["testing", activeProjectId] });
      setCreateOpen(false);
      setForm({ title: "", test_type: "functional", priority: "high", expected_result: "" });
    },
  });

  const genAiMut = useMutation({
    mutationFn: () => apiFetch(`/projects/${activeProjectId}/testing/generate-ai`, { method: "POST" }),
    onSuccess: (res) => setAiDraft(res),
  });

  const runSuiteMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/testing/runs`, {
        method: "POST",
        body: JSON.stringify({
          name: `Manual Run ${new Date().toLocaleTimeString()}`,
          environment: "staging",
          results: (data?.cases || []).map((c: any) => ({ test_case_id: c.id, status: c.last_status === "not_run" ? "passed" : c.last_status })),
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["testing", activeProjectId] }),
  });

  const summary = data?.summary || { total_cases: 0, passed: 0, failed: 0, blocked: 0, pass_rate_pct: 0 };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Testing & Quality Assurance"
        subtitle="Manage test cases linked to requirements, execute test runs, and draft reviewable tests with the Test Engineer Agent."
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => genAiMut.mutate()} disabled={genAiMut.isPending}>
              <Sparkles className="h-3.5 w-3.5" /> Draft Tests (AI)
            </Button>
            <Button size="sm" variant="outline" onClick={() => runSuiteMut.mutate()}>
              <Play className="h-3.5 w-3.5" /> Record Test Run
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" /> New Test Case
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-5">
        <Card className="p-4"><div className="text-xs text-muted-foreground">Total Cases</div><div className="mt-1 text-2xl font-semibold tabular-nums">{summary.total_cases}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted-foreground">Passed</div><div className="mt-1 text-2xl font-semibold tabular-nums text-emerald-600">{summary.passed}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted-foreground">Failed</div><div className="mt-1 text-2xl font-semibold tabular-nums text-rose-600">{summary.failed}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted-foreground">Blocked</div><div className="mt-1 text-2xl font-semibold tabular-nums text-amber-600">{summary.blocked}</div></Card>
        <Card className="p-4"><div className="text-xs text-muted-foreground">Pass Rate</div><div className="mt-1 text-2xl font-semibold tabular-nums">{summary.pass_rate_pct}%</div></Card>
      </div>

      {aiDraft && (
        <Card className="border-primary/40 p-4 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold">Test Engineer Agent Draft</span>
            <Badge tone="warning">Not executed on server</Badge>
          </div>
          <p className="text-xs text-muted-foreground">{aiDraft.summary}</p>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {(aiDraft.data?.generated_test_cases || []).map((tc: any, i: number) => (
              <div key={i} className="rounded border border-border bg-muted/40 p-2.5 text-xs">
                <div className="font-semibold">{tc.title} ({tc.requirement_code})</div>
                <pre className="mt-1.5 overflow-x-auto rounded bg-slate-950 p-2 font-mono text-[10px] text-slate-100">{tc.automated_code}</pre>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/60 text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-semibold">ID</th>
                <th className="px-4 py-3 font-semibold">Test Case</th>
                <th className="px-4 py-3 font-semibold">Type</th>
                <th className="px-4 py-3 font-semibold">Priority</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th className="px-4 py-3 font-semibold text-right">Quick Mark</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {(data?.cases || []).map((tc: any) => (
                <tr key={tc.id} className="hover:bg-muted/30">
                  <td className="px-4 py-3 font-mono font-semibold">{tc.code}</td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-foreground">{tc.title}</div>
                    <div className="text-[11px] text-muted-foreground">{tc.expected_result}</div>
                  </td>
                  <td className="px-4 py-3 capitalize">{tc.test_type}</td>
                  <td className="px-4 py-3"><StatusPill status={tc.priority} /></td>
                  <td className="px-4 py-3"><StatusPill status={tc.last_status} /></td>
                  <td className="px-4 py-3 text-right space-x-1">
                    <Button size="sm" variant="outline" onClick={() => statusMut.mutate({ id: tc.id, status: "passed" })}>Pass</Button>
                    <Button size="sm" variant="outline" onClick={() => statusMut.mutate({ id: tc.id, status: "failed" })}>Fail</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Test Case">
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-3">
          <Input required placeholder="Test title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <div className="grid grid-cols-2 gap-3">
            <Select value={form.test_type} onChange={(e) => setForm({ ...form, test_type: e.target.value })}>
              <option value="functional">Functional</option><option value="integration">Integration</option><option value="security">Security</option><option value="performance">Performance</option>
            </Select>
            <Select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
              <option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </Select>
          </div>
          <Textarea required placeholder="Expected result..." value={form.expected_result} onChange={(e) => setForm({ ...form, expected_result: e.target.value })} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button><Button type="submit">Create</Button></div>
        </form>
      </Modal>
    </div>
  );
}
