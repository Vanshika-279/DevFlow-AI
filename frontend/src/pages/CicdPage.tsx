import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch, Play, Sparkles } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { formatDuration, formatRelativeTime } from "@/lib/utils";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Button, Card, PageHeader, StatusPill } from "@/components/ui/primitives";

export function CicdPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [aiReport, setAiReport] = useState<any>(null);

  const { data: runs = [] } = useQuery({
    queryKey: ["pipelines", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/pipelines`),
    enabled: !!activeProjectId,
  });

  const triggerMut = useMutation({
    mutationFn: (simulate_status: string) =>
      apiFetch(`/projects/${activeProjectId}/pipelines/trigger`, {
        method: "POST",
        body: JSON.stringify({ branch: "main", environment: "staging", simulate_status }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["pipelines", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard-metrics"] });
    },
  });

  const analyzeMut = useMutation({
    mutationFn: () => apiFetch(`/projects/${activeProjectId}/pipelines/analyze-ai`, { method: "POST" }),
    onSuccess: (res) => setAiReport(res),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="CI/CD Pipeline Monitoring"
        subtitle="Track build stages, test jobs, container scans, deployments, and diagnose recurring failures with the CI/CD Analyst Agent."
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => analyzeMut.mutate()}>
              <Sparkles className="h-3.5 w-3.5" /> Analyze Failures (AI)
            </Button>
            <Button size="sm" onClick={() => triggerMut.mutate("success")}>
              <Play className="h-3.5 w-3.5" /> Trigger Staging Build
            </Button>
          </>
        }
      />

      {aiReport && (
        <Card className="border-primary/40 p-4 space-y-2">
          <div className="text-sm font-semibold">CI/CD Analyst Report</div>
          <p className="text-xs text-muted-foreground">{aiReport.summary}</p>
          {(aiReport.data?.diagnostics || []).map((d: any, i: number) => (
            <div key={i} className="rounded border border-rose-200 bg-rose-50/50 p-2.5 text-xs dark:border-rose-900 dark:bg-rose-950/30">
              <div className="font-mono font-semibold">{d.branch} @ {d.commit} — failed: {d.failed_stages.join(", ")}</div>
              <div className="mt-1 text-[11px] font-mono text-muted-foreground">{d.log_excerpt}</div>
              <div className="mt-1 text-[11px]">Suggestion: {d.suggestion}</div>
            </div>
          ))}
        </Card>
      )}

      <div className="space-y-4">
        {runs.map((r: any) => (
          <Card key={r.id} className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <StatusPill status={r.status} />
                <span className="text-sm font-semibold">{r.pipeline_name}</span>
                <Badge tone="neutral" className="font-mono"><GitBranch className="h-3 w-3" /> {r.branch}</Badge>
                <span className="font-mono text-[11px] text-muted-foreground">{r.commit_sha.slice(0, 7)}</span>
              </div>
              <div className="text-[11px] text-muted-foreground">
                {r.environment} · {formatDuration(r.duration_seconds)} · {formatRelativeTime(r.started_at)}
              </div>
            </div>
            <div className="text-xs text-muted-foreground">{r.commit_message}</div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {(r.jobs || []).map((j: any) => (
                <div key={j.id} className="rounded-md border border-border bg-muted/30 p-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-medium truncate">{j.stage_name}</span>
                    <StatusPill status={j.status} />
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-muted-foreground line-clamp-2">{j.log_excerpt}</div>
                </div>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
