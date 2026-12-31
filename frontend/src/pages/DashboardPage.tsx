import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Bug,
  CalendarClock,
  CheckCircle2,
  FileText,
  FolderKanban,
  Gauge,
  GitBranch,
  PackageCheck,
  Sparkles,
  TestTube2,
  Zap,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { apiFetch } from "@/lib/api";
import { formatRelativeTime } from "@/lib/utils";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Button, Card, PageHeader } from "@/components/ui/primitives";

const PIE_COLORS = ["#059669", "#DC2626", "#D97706", "#94A3B8"];

export function DashboardPage() {
  const { activeOrgId, activeProjectId } = useAppStore();

  const { data, isLoading } = useQuery({
    queryKey: ["dashboard-metrics", activeOrgId, activeProjectId],
    queryFn: () => {
      const qs = new URLSearchParams();
      if (activeOrgId) qs.set("organization_id", activeOrgId);
      if (activeProjectId) qs.set("project_id", activeProjectId);
      return apiFetch<any>(`/dashboard/metrics?${qs.toString()}`);
    },
    enabled: !!activeOrgId,
  });

  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-56 animate-pulse rounded bg-muted" />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[...Array(8)].map((_, i) => (
            <div key={i} className="h-24 animate-pulse rounded-lg bg-muted" />
          ))}
        </div>
      </div>
    );
  }

  const { kpis, charts, recent_activity, upcoming_deadlines, ai_insights } = data;

  const statCards = [
    { label: "Active Projects", value: kpis.active_projects, icon: FolderKanban, sub: `${kpis.active_sprints} active sprint(s)` },
    { label: "Open Requirements", value: kpis.open_requirements, icon: FileText, sub: "Draft / awaiting review" },
    { label: "Tasks Completed", value: kpis.tasks_completed, icon: CheckCircle2, sub: `${kpis.tasks_in_progress} in progress`, tone: "text-emerald-600" },
    { label: "Overdue Tasks", value: kpis.overdue_tasks, icon: AlertTriangle, sub: "Past due date", tone: kpis.overdue_tasks > 0 ? "text-rose-600" : undefined },
    { label: "Open Defects", value: kpis.open_bugs, icon: Bug, sub: "Unresolved bugs", tone: kpis.open_bugs > 0 ? "text-amber-600" : undefined },
    { label: "Test Pass Rate", value: `${kpis.test_pass_pct}%`, icon: TestTube2, sub: "Executed test cases", tone: kpis.test_pass_pct >= 85 ? "text-emerald-600" : "text-amber-600" },
    { label: "Sprint Velocity", value: `${kpis.sprint_velocity} pts`, icon: Zap, sub: "Avg completed/sprint" },
    { label: "Release Readiness", value: `${kpis.release_readiness}%`, icon: PackageCheck, sub: `CI/CD pass: ${kpis.cicd_pass_rate}%`, tone: kpis.release_readiness >= 85 ? "text-emerald-600" : "text-rose-600" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Engineering Command Dashboard"
        subtitle="Live metrics calculated directly from project database records, sprints, tests, defects, and CI/CD runs."
        actions={
          <>
            <Link to="/ai-center">
              <Button size="sm">
                <Bot className="h-3.5 w-3.5" /> Run AI Orchestrator
              </Button>
            </Link>
            <Link to="/agile">
              <Button size="sm" variant="outline">
                Open Scrum Board
              </Button>
            </Link>
          </>
        }
      />

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
        {statCards.map((s) => {
          const Icon = s.icon;
          return (
            <Card key={s.label} className="p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-muted-foreground">{s.label}</span>
                <Icon className="h-4 w-4 text-muted-foreground/75" />
              </div>
              <div className={`mt-2 text-2xl font-semibold tracking-tight tabular-nums ${s.tone || ""}`}>
                {s.value}
              </div>
              <div className="mt-1 text-[11px] text-muted-foreground">{s.sub}</div>
            </Card>
          );
        })}
      </div>

      {/* AI Insights Strip */}
      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Sparkles className="h-4 w-4 text-primary" />
            AI-Generated Project Insights
          </div>
          <Link to="/ai-center" className="text-xs font-medium text-primary hover:underline inline-flex items-center gap-1">
            Control Center <ArrowRight className="h-3 w-3" />
          </Link>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
          {ai_insights.map((ins: any, idx: number) => (
            <div key={idx} className="rounded-md border border-border bg-background/60 p-3">
              <div className="flex items-center justify-between gap-2">
                <Badge tone={ins.severity === "critical" ? "danger" : ins.severity === "warning" ? "warning" : "info"}>
                  {ins.agent}
                </Badge>
              </div>
              <div className="mt-2 text-xs font-medium text-foreground">{ins.title}</div>
              <div className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{ins.detail}</div>
            </div>
          ))}
        </div>
      </Card>

      {/* Primary Charts Row */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold">Sprint Burndown</h3>
            <span className="text-[11px] text-muted-foreground">Ideal vs Actual Remaining Points</span>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={charts.burndown}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                <YAxis tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line type="monotone" dataKey="ideal" name="Ideal" stroke="#94A3B8" strokeDasharray="5 4" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="actual" name="Actual Remaining" stroke="#2563EB" strokeWidth={2.5} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold">Sprint Velocity</h3>
            <span className="text-[11px] text-muted-foreground">Planned vs Completed Story Points</span>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={charts.velocity}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="sprint" tick={{ fontSize: 10 }} stroke="hsl(var(--muted-foreground))" />
                <YAxis tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="planned" name="Planned" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="completed" name="Completed" fill="#2563EB" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Secondary Charts Row */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-4">
          <h3 className="mb-3 text-sm font-semibold">Task Distribution</h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={charts.task_distribution} layout="vertical" margin={{ left: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="status" tick={{ fontSize: 11 }} width={76} />
                <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Bar dataKey="count" fill="#2563EB" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="mb-3 text-sm font-semibold">Defect Trends by Severity</h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={charts.defect_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="severity" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
                <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="open" name="Open" stroke="#DC2626" fill="#FEE2E2" />
                <Area type="monotone" dataKey="resolved" name="Resolved" stroke="#059669" fill="#D1FAE5" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-4">
          <h3 className="mb-3 text-sm font-semibold">Test Execution Results</h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={charts.test_results} dataKey="count" nameKey="status" cx="50%" cy="50%" innerRadius={48} outerRadius={74} paddingAngle={3}>
                  {charts.test_results.map((_: any, i: number) => (
                    <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Bottom Row: Activity + Deadlines + Project Progress */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-1">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Gauge className="h-4 w-4 text-primary" /> Project Progress
          </div>
          <div className="space-y-3.5">
            {charts.project_progress.map((p: any) => (
              <div key={p.id}>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium">
                    <span className="font-mono text-muted-foreground mr-1.5">{p.key}</span>
                    {p.name}
                  </span>
                  <span className="tabular-nums font-medium">{p.progress_pct}%</span>
                </div>
                <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${p.progress_pct}%` }} />
                </div>
                <div className="mt-1 text-[10px] text-muted-foreground">
                  {p.done_tasks}/{p.total_tasks} tasks complete
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4 lg:col-span-1">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <CalendarClock className="h-4 w-4 text-primary" /> Upcoming Deadlines
          </div>
          <div className="space-y-2.5">
            {upcoming_deadlines.length === 0 && (
              <p className="text-xs text-muted-foreground">No upcoming deadlines scheduled.</p>
            )}
            {upcoming_deadlines.slice(0, 6).map((d: any, idx: number) => (
              <div key={idx} className="flex items-center justify-between gap-2 rounded-md border border-border px-3 py-2 text-xs">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[10px] text-muted-foreground">{d.code}</span>
                    <span className="truncate font-medium">{d.title}</span>
                  </div>
                </div>
                <Badge tone={d.overdue ? "danger" : "neutral"}>{d.due_date}</Badge>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4 lg:col-span-1">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Activity className="h-4 w-4 text-primary" /> Recent Project Activity
          </div>
          <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
            {recent_activity.map((a: any) => (
              <div key={a.id} className="flex items-start justify-between gap-2 text-xs border-b border-border/60 pb-2 last:border-0">
                <div className="min-w-0">
                  <span className="font-medium text-foreground">{a.actor_name}</span>{" "}
                  <span className="text-muted-foreground">{a.summary}</span>
                </div>
                <span className="shrink-0 text-[10px] text-muted-foreground">{formatRelativeTime(a.created_at)}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
