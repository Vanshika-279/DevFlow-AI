import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Network } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Card, EmptyState, PageHeader, StatusPill } from "@/components/ui/primitives";

export function TraceabilityPage() {
  const { activeProjectId } = useAppStore();

  const { data, isLoading } = useQuery({
    queryKey: ["traceability", activeProjectId],
    queryFn: () => apiFetch<any>(`/projects/${activeProjectId}/requirements/traceability/matrix`),
    enabled: !!activeProjectId,
  });

  if (isLoading || !data) {
    return <div className="h-64 animate-pulse rounded-lg bg-muted" />;
  }

  const { rows, summary } = data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Traceability Matrix"
        subtitle="End-to-end linkage across Requirements → User Stories → Tasks → Test Cases → Defects → Releases."
      />

      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-5">
        <Card className="p-4">
          <div className="text-xs text-muted-foreground">Requirements</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.total_requirements}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-muted-foreground">Covered by Tests</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums text-emerald-600">
            {summary.requirements_with_tests}
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-muted-foreground">Req Test Coverage</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.test_coverage_pct}%</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-muted-foreground">Orphan Stories</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.orphan_stories}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-muted-foreground">Unlinked Tests</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.unlinked_test_cases}</div>
        </Card>
      </div>

      {rows.length === 0 ? (
        <EmptyState
          icon={Network}
          title="No requirements to trace"
          description="Add requirements and generate linked stories and tests to populate the traceability matrix."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/60 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Requirement</th>
                  <th className="px-4 py-3 font-semibold">User Stories</th>
                  <th className="px-4 py-3 font-semibold">Tasks</th>
                  <th className="px-4 py-3 font-semibold">Test Cases</th>
                  <th className="px-4 py-3 font-semibold">Defects</th>
                  <th className="px-4 py-3 font-semibold">Releases</th>
                  <th className="px-4 py-3 font-semibold">Coverage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((row: any) => (
                  <tr key={row.requirement.id} className="align-top hover:bg-muted/30">
                    <td className="px-4 py-3 min-w-[200px]">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-semibold text-foreground">{row.requirement.code}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">v{row.requirement.version}</span>
                      </div>
                      <div className="mt-0.5 text-muted-foreground">{row.requirement.title}</div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {row.stories.length === 0 && <span className="text-muted-foreground">—</span>}
                        {row.stories.map((s: any) => (
                          <Badge key={s.id} tone="info" className="font-mono">{s.code}</Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {row.tasks.length === 0 && <span className="text-muted-foreground">—</span>}
                        {row.tasks.map((t: any) => (
                          <Badge key={t.id} tone={t.status === "done" ? "success" : t.status === "blocked" ? "danger" : "neutral"} className="font-mono">
                            {t.code}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {row.test_cases.length === 0 && <span className="text-muted-foreground">—</span>}
                        {row.test_cases.map((tc: any) => (
                          <Badge key={tc.id} tone={tc.status === "passed" ? "success" : tc.status === "failed" ? "danger" : "neutral"} className="font-mono">
                            {tc.code}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {row.defects.length === 0 && <span className="text-muted-foreground">—</span>}
                        {row.defects.map((b: any) => (
                          <Badge key={b.id} tone={b.severity === "critical" ? "danger" : "warning"} className="font-mono">
                            {b.code}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {row.releases.length === 0 && <span className="text-muted-foreground">—</span>}
                        {row.releases.map((r: any) => (
                          <Badge key={r.id} tone="neutral" className="font-mono">{r.version}</Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusPill status={row.coverage_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
