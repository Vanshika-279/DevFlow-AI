import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Plus, Sparkles } from "lucide-react";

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

const COLUMNS = [
  { key: "backlog", label: "Backlog" },
  { key: "todo", label: "To Do" },
  { key: "in_progress", label: "In Progress" },
  { key: "in_review", label: "In Review" },
  { key: "testing", label: "Testing" },
  { key: "done", label: "Done" },
  { key: "blocked", label: "Blocked" },
];

export function AgilePage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [tab, setTab] = useState<"board" | "stories" | "sprints">("board");
  const [dragTaskId, setDragTaskId] = useState<string | null>(null);
  const [taskModal, setTaskModal] = useState(false);
  const [storyModal, setStoryModal] = useState(false);
  const [retroOutput, setRetroOutput] = useState<any>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [taskForm, setTaskForm] = useState({ title: "", priority: "high", story_points: 3, sprint_id: "" });
  const [storyForm, setStoryForm] = useState({ title: "", as_a: "developer", i_want: "", so_that: "", story_points: 5, priority: "high" });

  const { data: tasks = [] } = useQuery({
    queryKey: ["tasks", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/agile/tasks`),
    enabled: !!activeProjectId,
  });

  const { data: stories = [] } = useQuery({
    queryKey: ["stories", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/agile/stories`),
    enabled: !!activeProjectId,
  });

  const { data: sprints = [] } = useQuery({
    queryKey: ["sprints", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/agile/sprints`),
    enabled: !!activeProjectId,
  });

  const moveMut = useMutation({
    mutationFn: ({ taskId, status }: { taskId: string; status: string }) =>
      apiFetch(`/projects/${activeProjectId}/agile/tasks/${taskId}/move`, {
        method: "POST",
        body: JSON.stringify({ status, position: 0 }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tasks", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard-metrics"] });
    },
    onError: (err: any) => setErrorMsg(err.message),
  });

  const createTaskMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/agile/tasks`, {
        method: "POST",
        body: JSON.stringify({
          title: taskForm.title,
          priority: taskForm.priority,
          story_points: Number(taskForm.story_points),
          sprint_id: taskForm.sprint_id || null,
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tasks", activeProjectId] });
      setTaskModal(false);
      setTaskForm({ title: "", priority: "high", story_points: 3, sprint_id: "" });
    },
  });

  const createStoryMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/agile/stories`, {
        method: "POST",
        body: JSON.stringify({ ...storyForm, story_points: Number(storyForm.story_points) }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["stories", activeProjectId] });
      setStoryModal(false);
      setStoryForm({ title: "", as_a: "developer", i_want: "", so_that: "", story_points: 5, priority: "high" });
    },
  });

  const genRetroMut = useMutation({
    mutationFn: (sprintId: string) =>
      apiFetch(`/projects/${activeProjectId}/agile/sprints/${sprintId}/retrospective/generate`, {
        method: "POST",
      }),
    onSuccess: (data) => setRetroOutput(data),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Agile & Scrum Management"
        subtitle="Drag-and-drop Scrum board with backend-validated transitions, INVEST user stories, sprints, and AI retrospectives."
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => setStoryModal(true)}>
              <Plus className="h-3.5 w-3.5" /> New User Story
            </Button>
            <Button size="sm" onClick={() => setTaskModal(true)}>
              <Plus className="h-3.5 w-3.5" /> New Task
            </Button>
          </>
        }
      />

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <AlertCircle className="h-4 w-4" /> {errorMsg}
        </div>
      )}

      <div className="flex items-center gap-2 border-b border-border pb-2">
        {[
          { id: "board", label: `Scrum Board (${tasks.length})` },
          { id: "stories", label: `User Stories (${stories.length})` },
          { id: "sprints", label: `Sprints & Retrospectives (${sprints.length})` },
        ].map((t) => (
          <Button
            key={t.id}
            size="sm"
            variant={tab === t.id ? "default" : "ghost"}
            onClick={() => setTab(t.id as any)}
          >
            {t.label}
          </Button>
        ))}
      </div>

      {tab === "board" && (
        <div className="flex gap-3 overflow-x-auto pb-4">
          {COLUMNS.map((col) => {
            const colTasks = tasks.filter((t: any) => t.status === col.key);
            const pts = colTasks.reduce((acc: number, t: any) => acc + (t.story_points || 0), 0);
            return (
              <div
                key={col.key}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => {
                  if (dragTaskId) {
                    moveMut.mutate({ taskId: dragTaskId, status: col.key });
                    setDragTaskId(null);
                  }
                }}
                className="flex w-[248px] shrink-0 flex-col rounded-lg border border-border bg-muted/40 p-2.5"
              >
                <div className="mb-2.5 flex items-center justify-between px-1">
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-semibold">{col.label}</span>
                    <span className="rounded-full bg-surface px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground border border-border">
                      {colTasks.length}
                    </span>
                  </div>
                  <span className="text-[10px] font-mono text-muted-foreground">{pts} pt</span>
                </div>

                <div className="space-y-2 min-h-[260px]">
                  {colTasks.map((t: any) => (
                    <div
                      key={t.id}
                      draggable
                      onDragStart={() => setDragTaskId(t.id)}
                      className="cursor-grab rounded-md border border-border bg-card p-3 shadow-xs active:cursor-grabbing hover:border-primary/50 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[10px] font-semibold text-muted-foreground">{t.code}</span>
                        <StatusPill status={t.priority} />
                      </div>
                      <div className="mt-1.5 text-xs font-medium leading-snug text-foreground">{t.title}</div>
                      {t.blocker_reason && (
                        <div className="mt-1.5 rounded bg-rose-50 px-2 py-1 text-[10px] text-rose-700 dark:bg-rose-950/50 dark:text-rose-300">
                          {t.blocker_reason}
                        </div>
                      )}
                      <div className="mt-2.5 flex items-center justify-between text-[10px] text-muted-foreground">
                        <span>{t.assignee_name || "Unassigned"}</span>
                        <span className="rounded bg-muted px-1.5 py-0.5 font-mono font-medium text-foreground">
                          {t.story_points} pt
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {tab === "stories" && (
        <div className="space-y-3">
          {stories.map((s: any) => (
            <Card key={s.id} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-semibold">{s.code}</span>
                  <StatusPill status={s.priority} />
                  <StatusPill status={s.status} />
                </div>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Badge tone="info">Value: {s.business_value}</Badge>
                  <Badge tone="neutral">{s.story_points} pts</Badge>
                </div>
              </div>
              <h3 className="mt-2 text-sm font-semibold">{s.title}</h3>
              <p className="mt-1 text-xs italic text-muted-foreground">{s.description}</p>
            </Card>
          ))}
        </div>
      )}

      {tab === "sprints" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {sprints.map((sp: any) => (
              <Card key={sp.id} className="p-4">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-semibold">{sp.name}</h3>
                      <StatusPill status={sp.status} />
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">{sp.goal || "No sprint goal set."}</p>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => genRetroMut.mutate(sp.id)}>
                    <Sparkles className="h-3.5 w-3.5" /> AI Retro
                  </Button>
                </div>
                <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
                  <div className="rounded bg-muted/60 p-2">
                    <div className="font-semibold tabular-nums">{sp.capacity_points}</div>
                    <div className="text-[10px] text-muted-foreground">Capacity pts</div>
                  </div>
                  <div className="rounded bg-muted/60 p-2">
                    <div className="font-semibold tabular-nums">{sp.completed_points}</div>
                    <div className="text-[10px] text-muted-foreground">Completed pts</div>
                  </div>
                  <div className="rounded bg-muted/60 p-2">
                    <div className="font-semibold tabular-nums">{sp.blocked_count}</div>
                    <div className="text-[10px] text-muted-foreground">Blocked tasks</div>
                  </div>
                </div>
                <div className="mt-2.5 text-[11px] text-muted-foreground">
                  {sp.start_date} → {sp.end_date} ({sp.duration_days} days)
                </div>
              </Card>
            ))}
          </div>

          {retroOutput && (
            <Card className="p-5 border-primary/40">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-primary" /> AI Retrospective Summary
                </h3>
                <Badge tone={retroOutput.is_mock ? "warning" : "success"}>
                  {retroOutput.is_mock ? "Mock AI" : "Live LLM"}
                </Badge>
              </div>
              <p className="mt-2 text-xs text-muted-foreground">{retroOutput.ai_summary}</p>
              <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3 text-xs">
                <div className="rounded-md bg-emerald-50/70 p-3 dark:bg-emerald-950/30">
                  <div className="font-semibold text-emerald-800 dark:text-emerald-300 mb-1">Went Well</div>
                  {(retroOutput.went_well || []).map((x: string, i: number) => (
                    <div key={i} className="flex items-start gap-1.5 mt-1"><CheckCircle2 className="h-3.5 w-3.5 mt-0.5 shrink-0 text-emerald-600" />{x}</div>
                  ))}
                </div>
                <div className="rounded-md bg-amber-50/70 p-3 dark:bg-amber-950/30">
                  <div className="font-semibold text-amber-800 dark:text-amber-300 mb-1">Needs Improvement</div>
                  {(retroOutput.needs_improvement || []).map((x: string, i: number) => (
                    <div key={i} className="mt-1">• {x}</div>
                  ))}
                </div>
                <div className="rounded-md bg-blue-50/70 p-3 dark:bg-blue-950/30">
                  <div className="font-semibold text-blue-800 dark:text-blue-300 mb-1">Action Items</div>
                  {(retroOutput.action_items || []).map((x: string, i: number) => (
                    <div key={i} className="mt-1">• {x}</div>
                  ))}
                </div>
              </div>
            </Card>
          )}
        </div>
      )}

      <Modal open={taskModal} onClose={() => setTaskModal(false)} title="Create Sprint Task">
        <form onSubmit={(e) => { e.preventDefault(); createTaskMut.mutate(); }} className="space-y-3">
          <Input required placeholder="Task title" value={taskForm.title} onChange={(e) => setTaskForm({ ...taskForm, title: e.target.value })} />
          <div className="grid grid-cols-3 gap-2">
            <Select value={taskForm.priority} onChange={(e) => setTaskForm({ ...taskForm, priority: e.target.value })}>
              <option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </Select>
            <Input type="number" min={1} max={21} value={taskForm.story_points} onChange={(e) => setTaskForm({ ...taskForm, story_points: Number(e.target.value) })} />
            <Select value={taskForm.sprint_id} onChange={(e) => setTaskForm({ ...taskForm, sprint_id: e.target.value })}>
              <option value="">Backlog</option>
              {sprints.map((sp: any) => <option key={sp.id} value={sp.id}>{sp.name}</option>)}
            </Select>
          </div>
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setTaskModal(false)}>Cancel</Button><Button type="submit">Create Task</Button></div>
        </form>
      </Modal>

      <Modal open={storyModal} onClose={() => setStoryModal(false)} title="Create User Story">
        <form onSubmit={(e) => { e.preventDefault(); createStoryMut.mutate(); }} className="space-y-3">
          <Input required placeholder="Story title" value={storyForm.title} onChange={(e) => setStoryForm({ ...storyForm, title: e.target.value })} />
          <Input required placeholder="As a [user role]..." value={storyForm.as_a} onChange={(e) => setStoryForm({ ...storyForm, as_a: e.target.value })} />
          <Textarea required placeholder="I want [functionality]..." value={storyForm.i_want} onChange={(e) => setStoryForm({ ...storyForm, i_want: e.target.value })} />
          <Textarea required placeholder="So that [benefit]..." value={storyForm.so_that} onChange={(e) => setStoryForm({ ...storyForm, so_that: e.target.value })} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setStoryModal(false)}>Cancel</Button><Button type="submit">Create Story</Button></div>
        </form>
      </Modal>
    </div>
  );
}
