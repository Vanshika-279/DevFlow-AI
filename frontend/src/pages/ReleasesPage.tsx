import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, PackageCheck, Plus, Sparkles } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  Input,
  Modal,
  PageHeader,
  StatusPill,
  Textarea,
} from "@/components/ui/primitives";

export function ReleasesPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [open, setOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [form, setForm] = useState({ version: "v2.5.0", name: "", description: "" });

  const { data: releases = [] } = useQuery({
    queryKey: ["releases", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/releases`),
    enabled: !!activeProjectId,
  });

  const createMut = useMutation({
    mutationFn: () => apiFetch(`/projects/${activeProjectId}/releases`, { method: "POST", body: JSON.stringify(form) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["releases", activeProjectId] });
      setOpen(false);
      setForm({ version: "v2.5.0", name: "", description: "" });
    },
  });

  const evalMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/projects/${activeProjectId}/releases/${id}/evaluate-ai`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["releases", activeProjectId] }),
  });

  const pubMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/projects/${activeProjectId}/releases/${id}/publish`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["releases", activeProjectId] });
    },
    onError: (err: any) => setErrorMsg(err.message),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Release Management & Readiness Gates"
        subtitle="Evidence-based release gating computed from unresolved defects, test pass rates, and live CI/CD pipeline runs."
        actions={
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus className="h-3.5 w-3.5" /> Plan Release
          </Button>
        }
      />

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <AlertCircle className="h-4 w-4 shrink-0" /> {errorMsg}
        </div>
      )}

      <div className="space-y-4">
        {releases.map((r: any) => {
          const report = r.readiness_report || {};
          return (
            <Card key={r.id} className="p-5 space-y-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex items-center gap-2.5">
                    <PackageCheck className="h-5 w-5 text-primary" />
                    <span className="font-mono text-base font-bold">{r.version}</span>
                    <span className="text-base font-semibold">{r.name}</span>
                    <StatusPill status={report.recommended_status || r.status} />
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">{r.description}</p>
                </div>
                <div className="flex items-center gap-2">
                  <div className="rounded-md border border-border px-3 py-1.5 text-center">
                    <div className="text-[10px] text-muted-foreground">Readiness</div>
                    <div className="text-lg font-bold tabular-nums">{r.readiness_score}/100</div>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => evalMut.mutate(r.id)}>
                    <Sparkles className="h-3.5 w-3.5" /> Generate Notes
                  </Button>
                  {r.status !== "released" && (
                    <Button size="sm" onClick={() => pubMut.mutate(r.id)}>Publish Release</Button>
                  )}
                </div>
              </div>

              {report.recommendation && (
                <div className="rounded-md bg-muted/60 px-3 py-2 text-xs font-medium">{report.recommendation}</div>
              )}

              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-4">
                {(report.gates || []).map((g: any, i: number) => (
                  <div key={i} className="rounded-md border border-border p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">{g.name}</span>
                      <StatusPill status={g.status} />
                    </div>
                    <p className="mt-1 text-[11px] text-muted-foreground">{g.evidence}</p>
                    <div className="mt-1.5 text-[10px] font-mono text-muted-foreground">
                      Score: {g.score}/{g.weight}
                    </div>
                  </div>
                ))}
              </div>

              {r.release_notes && (
                <div>
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Draft Release Notes</div>
                  <pre className="whitespace-pre-wrap rounded-md border border-border bg-muted/30 p-3 font-mono text-[11px]">
                    {r.release_notes}
                  </pre>
                </div>
              )}
            </Card>
          );
        })}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Plan New Release">
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-3">
          <Input required placeholder="Version (e.g., v2.5.0)" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} />
          <Input required placeholder="Release name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <Textarea placeholder="Release scope description..." value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit">Create Release</Button></div>
        </form>
      </Modal>
    </div>
  );
}
