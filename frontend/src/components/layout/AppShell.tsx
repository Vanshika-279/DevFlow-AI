import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Bell,
  Bot,
  Bug,
  ChevronLeft,
  ChevronRight,
  FileText,
  FolderKanban,
  GitBranch,
  GitPullRequest,
  KanbanSquare,
  LayoutDashboard,
  LogOut,
  Moon,
  Network,
  PackageCheck,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  TestTube2,
  Workflow,
} from "lucide-react";

import { apiFetch } from "@/lib/api";
import { cn, formatRelativeTime } from "@/lib/utils";
import { useAppStore } from "@/store/useAppStore";
import { Badge, Button } from "@/components/ui/primitives";

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { to: "/dashboard", icon: LayoutDashboard, label: "Overview" },
      { to: "/projects", icon: FolderKanban, label: "Projects" },
    ],
  },
  {
    label: "Planning & Specs",
    items: [
      { to: "/requirements", icon: FileText, label: "Requirements" },
      { to: "/traceability", icon: Network, label: "Traceability" },
      { to: "/agile", icon: KanbanSquare, label: "Backlog & Sprints" },
    ],
  },
  {
    label: "Multi-Agent AI",
    items: [{ to: "/ai-center", icon: Bot, label: "AI Control Center" }],
  },
  {
    label: "Engineering & QA",
    items: [
      { to: "/code-review", icon: GitPullRequest, label: "Code Reviews" },
      { to: "/testing", icon: TestTube2, label: "Testing & QA" },
      { to: "/bugs", icon: Bug, label: "Bugs & Defects" },
      { to: "/cicd", icon: GitBranch, label: "CI/CD Pipelines" },
      { to: "/releases", icon: PackageCheck, label: "Releases" },
    ],
  },
  {
    label: "Insights & Admin",
    items: [
      { to: "/analytics", icon: BarChart3, label: "Analytics" },
      { to: "/settings", icon: Settings, label: "Settings & Team" },
    ],
  },
];

export function AppShell() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const {
    user,
    activeOrgId,
    activeProjectId,
    setActiveProject,
    clearAuth,
    refreshToken,
    theme,
    toggleTheme,
    sidebarCollapsed,
    toggleSidebar,
  } = useAppStore();

  const [notifOpen, setNotifOpen] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  const { data: projects = [] } = useQuery({
    queryKey: ["projects", activeOrgId],
    queryFn: () => apiFetch<any[]>(`/projects${activeOrgId ? `?organization_id=${activeOrgId}` : ""}`),
    enabled: !!user,
  });

  useEffect(() => {
    if (projects.length > 0 && (!activeProjectId || !projects.some((p: any) => p.id === activeProjectId))) {
      setActiveProject(projects[0].id);
    }
  }, [projects, activeProjectId, setActiveProject]);

  const { data: aiStatus } = useQuery({
    queryKey: ["ai-status"],
    queryFn: () => apiFetch<any>("/ai/status"),
    staleTime: 60_000,
  });

  const { data: notifData } = useQuery({
    queryKey: ["notifications", activeOrgId],
    queryFn: () => apiFetch<any>(`/notifications${activeOrgId ? `?organization_id=${activeOrgId}` : ""}`),
    enabled: !!user,
    refetchInterval: 30_000,
  });

  // Real-time WebSocket updates scoped to active project
  useEffect(() => {
    if (!activeProjectId) return;
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${protocol}://${window.location.host}/ws/project:${activeProjectId}`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
      ws.onerror = () => setWsConnected(false);
      ws.onmessage = () => {
        qc.invalidateQueries({ queryKey: ["dashboard-metrics"] });
        qc.invalidateQueries({ queryKey: ["tasks", activeProjectId] });
        qc.invalidateQueries({ queryKey: ["ai-executions", activeProjectId] });
        qc.invalidateQueries({ queryKey: ["notifications"] });
      };
    } catch {
      setWsConnected(false);
    }
    return () => {
      ws?.close();
    };
  }, [activeProjectId, qc]);

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
    } catch {
      // ignore
    }
    clearAuth();
    navigate("/login");
  };

  const activeOrg = user?.organizations?.find((o) => o.id === activeOrgId) || user?.organizations?.[0];

  return (
    <div className="flex h-screen overflow-hidden bg-background text-foreground">
      {/* Left Navigation Sidebar */}
      <aside
        className={cn(
          "flex shrink-0 flex-col border-r border-border bg-surface transition-all duration-200",
          sidebarCollapsed ? "w-[68px]" : "w-[244px]"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-3.5">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-xs">
              <Workflow className="h-4 w-4" />
            </div>
            {!sidebarCollapsed && (
              <div className="truncate">
                <div className="text-sm font-semibold tracking-tight leading-none">DevFlow AI</div>
                <div className="mt-0.5 text-[10px] font-medium text-muted-foreground">SDLC Platform</div>
              </div>
            )}
          </div>
          <button
            onClick={toggleSidebar}
            className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label="Toggle sidebar"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-5">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              {!sidebarCollapsed && (
                <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground/80">
                  {group.label}
                </div>
              )}
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      title={sidebarCollapsed ? item.label : undefined}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                          isActive
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:bg-muted hover:text-foreground",
                          sidebarCollapsed && "justify-center px-0"
                        )
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-border p-3">
          {!sidebarCollapsed && (
            <div className="mb-2.5 flex items-center gap-2 rounded-md bg-muted/60 px-2.5 py-2">
              <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-primary" />
              <div className="min-w-0">
                <div className="truncate text-[11px] font-medium text-foreground">
                  {activeOrg?.name || "Workspace"}
                </div>
                <div className="truncate text-[10px] capitalize text-muted-foreground">
                  {(activeOrg?.role || "member").replace(/_/g, " ")}
                </div>
              </div>
            </div>
          )}
          <div className={cn("flex items-center", sidebarCollapsed ? "justify-center" : "justify-between gap-2")}>
            {!sidebarCollapsed && (
              <div className="min-w-0">
                <div className="truncate text-xs font-medium">{user?.full_name}</div>
                <div className="truncate text-[10px] text-muted-foreground">{user?.email}</div>
              </div>
            )}
            <Button variant="ghost" size="icon" onClick={handleLogout} title="Sign out">
              <LogOut className="h-4 w-4 text-muted-foreground" />
            </Button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border bg-surface px-5">
          <div className="flex items-center gap-3 min-w-0">
            <label className="text-xs font-medium text-muted-foreground hidden sm:block">Project</label>
            <select
              value={activeProjectId || ""}
              onChange={(e) => setActiveProject(e.target.value)}
              className="h-8 rounded-md border border-input bg-background px-2.5 text-xs font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label="Active project switcher"
            >
              {projects.length === 0 && <option value="">No projects yet</option>}
              {projects.map((p: any) => (
                <option key={p.id} value={p.id}>
                  {p.key} — {p.name}
                </option>
              ))}
            </select>

            {aiStatus && (
              <Badge tone={aiStatus.is_mock ? "warning" : "success"} className="hidden md:inline-flex">
                <Sparkles className="h-3 w-3" />
                {aiStatus.is_mock ? "Mock AI Mode (Dev)" : `Live: ${aiStatus.active_provider}`}
              </Badge>
            )}
          </div>

          <div className="flex items-center gap-2">
            <div
              className="hidden sm:flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-[11px] text-muted-foreground"
              title="Real-time WebSocket connection status"
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  wsConnected ? "bg-emerald-500" : "bg-slate-400"
                )}
              />
              {wsConnected ? "Live" : "Syncing"}
            </div>

            <Button variant="ghost" size="icon" onClick={toggleTheme} title="Toggle light/dark theme">
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </Button>

            {/* Notifications popover */}
            <div className="relative">
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setNotifOpen((o) => !o)}
                aria-label="Notifications"
                className="relative"
              >
                <Bell className="h-4 w-4" />
                {(notifData?.unread_count || 0) > 0 && (
                  <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-rose-500" />
                )}
              </Button>
              {notifOpen && (
                <div className="absolute right-0 top-10 z-40 w-80 rounded-xl border border-border bg-card shadow-elevated">
                  <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
                    <span className="text-xs font-semibold">Notifications</span>
                    <button
                      onClick={async () => {
                        await apiFetch(`/notifications/read-all${activeOrgId ? `?organization_id=${activeOrgId}` : ""}`, { method: "POST" });
                        qc.invalidateQueries({ queryKey: ["notifications"] });
                      }}
                      className="text-[11px] font-medium text-primary hover:underline"
                    >
                      Mark all read
                    </button>
                  </div>
                  <div className="max-h-80 overflow-y-auto divide-y divide-border">
                    {(notifData?.items || []).slice(0, 8).map((n: any) => (
                      <div
                        key={n.id}
                        className={cn("px-3.5 py-2.5 text-xs", !n.is_read && "bg-accent/40")}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-foreground">{n.title}</span>
                          <span className="text-[10px] text-muted-foreground">{formatRelativeTime(n.created_at)}</span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-muted-foreground">{n.message}</p>
                      </div>
                    ))}
                    {(notifData?.items || []).length === 0 && (
                      <div className="px-4 py-6 text-center text-xs text-muted-foreground">No notifications yet.</div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Scrollable Workspace View */}
        <main className="flex-1 overflow-y-auto p-5 lg:p-6">
          <div className="mx-auto max-w-[1440px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
