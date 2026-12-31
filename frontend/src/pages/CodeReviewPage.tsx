import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, GitPullRequest, Plus, Sparkles } from "lucide-react";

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

export function CodeReviewPage() {
  const qc = useQueryClient();
  const { activeProjectId } = useAppStore();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [commentText, setCommentText] = useState("");
  const [form, setForm] = useState({ title: "", source_branch: "feat/new-change", diff_content: "" });

  const { data: prs = [] } = useQuery({
    queryKey: ["prs", activeProjectId],
    queryFn: () => apiFetch<any[]>(`/projects/${activeProjectId}/pull-requests`),
    enabled: !!activeProjectId,
  });

  const activePr = prs.find((p: any) => p.id === selectedId) || prs[0];

  const reviewMut = useMutation({
    mutationFn: (prId: string) =>
      apiFetch(`/projects/${activeProjectId}/pull-requests/${prId}/ai-review`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["prs", activeProjectId] }),
  });

  const commentMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/pull-requests/${activePr.id}/comments`, {
        method: "POST",
        body: JSON.stringify({ body: commentText }),
      }),
    onSuccess: () => {
      setCommentText("");
      qc.invalidateQueries({ queryKey: ["prs", activeProjectId] });
    },
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${activeProjectId}/pull-requests`, {
        method: "POST",
        body: JSON.stringify(form),
      }),
    onSuccess: (created: any) => {
      qc.invalidateQueries({ queryKey: ["prs", activeProjectId] });
      setSelectedId(created.id);
      setCreateOpen(false);
      setForm({ title: "", source_branch: "feat/new-change", diff_content: "" });
    },
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Code & Pull Request Reviews"
        subtitle="Inspect linked pull request diffs and run the Code Reviewer Agent (distinguishes confirmed issues from potential concerns)."
        actions={
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-3.5 w-3.5" /> Submit PR / Diff
          </Button>
        }
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="space-y-2.5">
          {prs.map((pr: any) => (
            <Card
              key={pr.id}
              onClick={() => setSelectedId(pr.id)}
              className={`cursor-pointer p-4 transition-colors ${activePr?.id === pr.id ? "border-primary bg-accent/30" : "hover:bg-muted/40"}`}
            >
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold">
                  <GitPullRequest className="h-3.5 w-3.5 text-primary" /> #{pr.number}
                </span>
                <StatusPill status={pr.status} />
              </div>
              <div className="mt-1.5 text-xs font-semibold">{pr.title}</div>
              <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                {pr.source_branch} → {pr.target_branch} · +{pr.additions} / -{pr.deletions}
              </div>
            </Card>
          ))}
        </div>

        <div className="lg:col-span-2 space-y-4">
          {activePr && (
            <>
              <Card className="p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold">#{activePr.number} {activePr.title}</h3>
                    <p className="text-xs text-muted-foreground">{activePr.description}</p>
                  </div>
                  <Button size="sm" onClick={() => reviewMut.mutate(activePr.id)} disabled={reviewMut.isPending}>
                    <Sparkles className="h-3.5 w-3.5" /> {reviewMut.isPending ? "Reviewing..." : "Run AI Code Review"}
                  </Button>
                </div>

                {activePr.ai_review_summary?.disclaimer && (
                  <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50/70 p-2.5 text-[11px] text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                    <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                    <span>{activePr.ai_review_summary.disclaimer}</span>
                  </div>
                )}

                <pre className="overflow-x-auto rounded-md border border-border bg-slate-950 p-3.5 font-mono text-[11px] leading-relaxed text-slate-100">
                  {activePr.diff_content || "No diff content provided."}
                </pre>
              </Card>

              <Card className="p-4 space-y-3">
                <h4 className="text-sm font-semibold">Review Comments & Findings ({activePr.comments?.length || 0})</h4>
                <div className="space-y-2.5">
                  {(activePr.comments || []).map((c: any) => (
                    <div key={c.id} className="rounded-md border border-border p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold">{c.author_label}</span>
                          {c.is_ai && (
                            <Badge tone={c.finding_type === "confirmed_issue" ? "danger" : "warning"}>
                              {c.finding_type.replace("_", " ")}
                            </Badge>
                          )}
                          <StatusPill status={c.severity} />
                        </div>
                        {c.line_number && <span className="font-mono text-[10px] text-muted-foreground">Line {c.line_number}</span>}
                      </div>
                      <p className="mt-1.5 text-muted-foreground">{c.body}</p>
                    </div>
                  ))}
                </div>
                <div className="flex gap-2 pt-2">
                  <Input value={commentText} onChange={(e) => setCommentText(e.target.value)} placeholder="Add review comment..." />
                  <Button size="sm" onClick={() => commentMut.mutate()} disabled={!commentText.trim()}>Comment</Button>
                </div>
              </Card>
            </>
          )}
        </div>
      </div>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Submit Pull Request / Diff">
        <form onSubmit={(e) => { e.preventDefault(); createMut.mutate(); }} className="space-y-3">
          <Input required placeholder="PR title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <Input required placeholder="Source branch" value={form.source_branch} onChange={(e) => setForm({ ...form, source_branch: e.target.value })} />
          <Textarea required className="min-h-[160px] font-mono text-xs" placeholder="Paste unified diff snippet..." value={form.diff_content} onChange={(e) => setForm({ ...form, diff_content: e.target.value })} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button><Button type="submit">Submit PR</Button></div>
        </form>
      </Modal>
    </div>
  );
}
