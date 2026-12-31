import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Sparkles } from "lucide-react";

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

export function BugsPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    severity: "high",
    affected_component: "",
    error_logs: "",
  });

  const { data: bugs = [] } = useQuery({
    queryKey: ["bugs", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/bugs`),
    enabled: !!activeProjectId,
  });

  const createMut = useMutation({
    mutationFn: () => apiFetch(`/projects/${activeProjectId}/bugs`, { method: "POST", body: JSON.stringify(form) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bugs", activeProjectId] });
      setOpen(false);
      setForm({ title: "", description: "", severity: "high", affected_component: "", error_logs: "" });
    },
  });

  const investigateMut = useMutation({
    mutationFn: (bugId: string) => apiFetch(`/projects/${activeProjectId}/bugs/${bugId}/investigate`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["bugs", activeProjectId] }),
  });

  const updateMut = useMutation({
    mutationFn: ({ bugId, status }: { bugId: string; status: string }) =>
      apiFetch(`/projects/${activeProjectId}/bugs/${bugId}`, {
        method: "PATCH",
        body: JSON.stringify({ status, root_cause_verified: status === "verified" }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bugs", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["releases", activeProjectId] });
    },
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bugs & Defect Management"
        subtitle="Track defects linked to failed tests & tasks, and run the Bug Investigator Agent for unverified root-cause hypotheses."
        actions={
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus className="h-3.5 w-3.5" /> Report Bug
          </Button>
        }
      />

      <div className="space-y-3">
        {bugs.map((b: any) => (
          <Card key={b.id} className="p-4 space-y-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-semibold">{b.code}</span>
                  <StatusPill status={b.severity} />
                  <StatusPill status={b.status} />
                  {b.affected_component && <Badge tone="neutral" className="font-mono">{b.affected_component}</Badge>}
                  {b.root_cause_verified && <Badge tone="success">Root cause verified</Badge>}
                </div>
                <h3 className="text-sm font-semibold">{b.title}</h3>
                <p className="text-xs text-muted-foreground">{b.description}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Button size="sm" variant="outline" onClick={() => investigateMut.mutate(b.id)} disabled={investigateMut.isPending}>
                  <Sparkles className="h-3.5 w-3.5" /> Investigate (AI)
                </Button>
                {b.status !== "verified" && b.status !== "closed" && (
                  <Button size="sm" onClick={() => updateMut.mutate({ bugId: b.id, status: "verified" })}>
                    Mark Verified
                  </Button>
                )}
              </div>
            </div>

            {b.error_logs && (
              <pre className="overflow-x-auto rounded bg-slate-950 p-2.5 font-mono text-[11px] text-rose-200">{b.error_logs}</pre>
            )}

            {b.ai_investigation?.suspected_root_causes && (
              <div className="rounded-md border border-blue-200 bg-blue-50/60 p-3 text-xs dark:border-blue-900/60 dark:bg-blue-950/30 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-blue-900 dark:text-blue-200">AI Bug Investigator Analysis</span>
                  <Badge tone="warning">Suspected / Unverified</Badge>
                </div>
                <ul className="space-y-1 text-[11px]">
                  {b.ai_investigation.suspected_root_causes.map((rc: string, i: number) => (
                    <li key={i}>• {rc}</li>
                  ))}
                </ul>
                <p className="text-[10px] italic text-muted-foreground">{b.ai_investigation.disclaimer}</p>
              </div>
            )}
          </Card>
        ))}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Report Defect">
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-3">
          <Input required placeholder="Bug title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <div className="grid grid-cols-2 gap-3">
            <Select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              <option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </Select>
            <Input placeholder="Affected component" value={form.affected_component} onChange={(e) => setForm({ ...form, affected_component: e.target.value })} />
          </div>
          <Textarea required placeholder="Description & steps to reproduce..." value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <Textarea className="font-mono text-xs" placeholder="Error logs / stack trace..." value={form.error_logs} onChange={(e) => setForm({ ...form, error_logs: e.target.value })} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit">Log Bug</Button></div>
        </form>
      </Modal>
    </div>
  );
}
