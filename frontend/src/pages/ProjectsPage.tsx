import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, FolderKanban, GitBranch, Plus, Users } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Modal,
  PageHeader,
  Select,
  StatusPill,
  Textarea,
} from "@/components/ui/primitives";

export function ProjectsPage() {
  const qc = useQueryClient();
  const { activeOrgId, setActiveProject, activeProjectId } = useAppStore();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    key: "",
    name: "",
    description: "",
    priority: "high",
    tech_stack: "React, TypeScript, FastAPI, PostgreSQL",
    objectives: "",
    repo_url: "",
  });

  const { data: projects = [], isLoading } = useQuery({
    queryKey: ["projects", activeOrgId],
    queryFn: () => apiFetch<any[]>(`/projects${activeOrgId ? `?organization_id=${activeOrgId}` : ""}`),
    enabled: !!activeOrgId,
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch("/projects", {
        method: "POST",
        body: JSON.stringify({
          organization_id: activeOrgId,
          key: form.key.toUpperCase(),
          name: form.name,
          description: form.description,
          priority: form.priority,
          tech_stack: form.tech_stack.split(",").map((s) => s.trim()).filter(Boolean),
          objectives: form.objectives.split("\n").map((s) => s.trim()).filter(Boolean),
          repo_url: form.repo_url || null,
        }),
      }),
    onSuccess: (created: any) => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      setActiveProject(created.id);
      setOpen(false);
      setForm({ key: "", name: "", description: "", priority: "high", tech_stack: "React, TypeScript, FastAPI, PostgreSQL", objectives: "", repo_url: "" });
    },
  });

  const archiveMut = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/projects/${id}`, { method: "PATCH", body: JSON.stringify({ is_archived: true, status: "archived" }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        subtitle="Each project serves as an isolated context boundary for requirements, sprints, testing, releases, and RAG AI agents."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus className="h-4 w-4" /> New Project
          </Button>
        }
      />

      {!isLoading && projects.length === 0 ? (
        <EmptyState
          icon={FolderKanban}
          title="No projects yet"
          description="Create your first software project to begin engineering requirements and sprints."
          action={<Button onClick={() => setOpen(true)}>Create Project</Button>}
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {projects.map((p: any) => (
            <Card
              key={p.id}
              className={`p-5 transition-shadow hover:shadow-elevated ${activeProjectId === p.id ? "ring-1 ring-primary" : ""}`}
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-semibold">{p.key}</span>
                    <StatusPill status={p.priority} />
                    {p.is_demo && <Badge tone="warning">Demo</Badge>}
                  </div>
                  <h3 className="mt-2 text-base font-semibold tracking-tight">{p.name}</h3>
                  <p className="mt-1 text-xs text-muted-foreground">{p.description || "No description provided."}</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="sm"
                    variant={activeProjectId === p.id ? "default" : "outline"}
                    onClick={() => setActiveProject(p.id)}
                  >
                    {activeProjectId === p.id ? "Active" : "Select"}
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    title="Archive project"
                    onClick={() => archiveMut.mutate(p.id)}
                  >
                    <Archive className="h-4 w-4 text-muted-foreground" />
                  </Button>
                </div>
              </div>

              {p.tech_stack?.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {p.tech_stack.map((t: string) => (
                    <span key={t} className="rounded-md bg-muted/80 px-2 py-0.5 font-mono text-[10px] text-foreground">
                      {t}
                    </span>
                  ))}
                </div>
              )}

              <div className="mt-4">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-muted-foreground">Delivery progress ({p.tasks_done}/{p.tasks_total} tasks)</span>
                  <span className="font-semibold tabular-nums">{p.progress_pct}%</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-primary" style={{ width: `${p.progress_pct}%` }} />
                </div>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-[11px] text-muted-foreground">
                <div className="flex items-center gap-3">
                  <span className="inline-flex items-center gap-1"><Users className="h-3.5 w-3.5" /> {p.member_count} members</span>
                  <span>{p.requirements_count} reqs</span>
                  <span>{p.active_sprint_name || "No active sprint"}</span>
                </div>
                {p.repo_url && (
                  <span className="inline-flex items-center gap-1 font-mono text-[10px]">
                    <GitBranch className="h-3 w-3" /> {p.default_branch}
                  </span>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="Create Software Project" description="Defines an isolated SDLC and AI RAG context boundary.">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3.5"
        >
          <div className="grid grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium">Project Key</label>
              <Input required maxLength={10} placeholder="ORBIT" value={form.key} onChange={(e) => setForm({ ...form, key: e.target.value })} />
            </div>
            <div className="col-span-2 space-y-1">
              <label className="text-xs font-medium">Project Name</label>
              <Input required placeholder="Orbit Billing Engine" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">Description</label>
            <Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Core architecture and scope..." />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium">Priority</label>
              <Select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium">Repository URL</label>
              <Input value={form.repo_url} onChange={(e) => setForm({ ...form, repo_url: e.target.value })} placeholder="https://github.com/org/repo" />
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">Tech Stack (comma separated)</label>
            <Input value={form.tech_stack} onChange={(e) => setForm({ ...form, tech_stack: e.target.value })} />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">Objectives (one per line)</label>
            <Textarea value={form.objectives} onChange={(e) => setForm({ ...form, objectives: e.target.value })} placeholder="Achieve 99.95% uptime..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={createMut.isPending}>Create Project</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
