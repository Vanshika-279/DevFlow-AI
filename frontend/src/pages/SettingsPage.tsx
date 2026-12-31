import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Server, ShieldCheck, UserPlus } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import {
  Badge,
  Button,
  Card,
  Input,
  PageHeader,
  Select,
} from "@/components/ui/primitives";

export function SettingsPage() {
  const qc = useQueryClient();
  const { activeOrgId } = useAppStore();
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("developer");
  const [inviteFeedback, setInviteFeedback] = useState<string | null>(null);

  const { data: members = [] } = useQuery({
    queryKey: ["org-members", activeOrgId],
    queryFn: () => apiFetch<any[]>(`/orgs/${activeOrgId}/members`),
    enabled: !!activeOrgId,
  });

  const { data: settingsData } = useQuery({
    queryKey: ["settings-integrations", activeOrgId],
    queryFn: () => apiFetch<any>(`/settings/integrations?organization_id=${activeOrgId}`),
    enabled: !!activeOrgId,
  });

  const inviteMut = useMutation({
    mutationFn: () =>
      apiFetch(`/orgs/${activeOrgId}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      }),
    onSuccess: (res: any) => {
      setInviteFeedback(`Invitation created for ${res.email} (${res.role}).`);
      setInviteEmail("");
    },
    onError: (err: any) => setInviteFeedback(err.message),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings, Team & Integrations"
        subtitle="Manage RBAC team roles, invitations, AI providers, and runtime infrastructure status."
      />

      {/* Runtime Environment Status */}
      {settingsData && (
        <Card className="p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Server className="h-4 w-4 text-primary" /> Platform Runtime Diagnostics
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
            <div className="rounded-md border border-border p-3">
              <div className="text-muted-foreground">AI Provider</div>
              <div className="mt-1 flex items-center gap-2 font-semibold">
                {settingsData.ai_provider}
                <Badge tone={settingsData.is_ai_mock ? "warning" : "success"}>
                  {settingsData.is_ai_mock ? "MOCK" : "LIVE"}
                </Badge>
              </div>
            </div>
            <div className="rounded-md border border-border p-3">
              <div className="text-muted-foreground">Database Dialect</div>
              <div className="mt-1 font-semibold uppercase font-mono">{settingsData.database_dialect}</div>
            </div>
            <div className="rounded-md border border-border p-3">
              <div className="text-muted-foreground">Background Queue</div>
              <div className="mt-1 font-semibold">{settingsData.celery_enabled ? "Celery + Redis" : "Local ThreadPool Fallback"}</div>
            </div>
          </div>
        </Card>
      )}

      {/* Team Members & RBAC */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck className="h-4 w-4 text-primary" /> Team Members & RBAC Roles
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              inviteMut.mutate();
            }}
            className="flex flex-wrap items-center gap-2"
          >
            <Input
              required
              type="email"
              placeholder="teammate@company.com"
              className="w-52 h-8 text-xs"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
            />
            <Select className="w-40 h-8 text-xs" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
              <option value="org_admin">Org Admin</option>
              <option value="project_manager">Project Manager</option>
              <option value="scrum_master">Scrum Master</option>
              <option value="developer">Developer</option>
              <option value="qa_engineer">QA Engineer</option>
              <option value="viewer">Viewer</option>
            </Select>
            <Button size="sm" type="submit">
              <UserPlus className="h-3.5 w-3.5" /> Invite
            </Button>
          </form>
        </div>

        {inviteFeedback && <div className="text-xs text-primary">{inviteFeedback}</div>}

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/50 text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">Member</th>
                <th className="px-3 py-2.5">Role</th>
                <th className="px-3 py-2.5">Skills</th>
                <th className="px-3 py-2.5 text-right">Capacity</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {members.map((m: any) => (
                <tr key={m.id}>
                  <td className="px-3 py-2.5">
                    <div className="font-medium">{m.full_name}</div>
                    <div className="text-[11px] text-muted-foreground">{m.email}</div>
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge tone="info">{m.role.replace("_", " ")}</Badge>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {(m.skills || []).map((s: string) => (
                        <span key={s} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px]">{s}</span>
                      ))}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    {m.weekly_capacity_points} pts ({m.availability_pct}%)
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Integrations */}
      <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
        {(settingsData?.integrations || []).map((ig: any) => (
          <Card key={ig.id} className="p-4 flex items-center justify-between gap-3">
            <div>
              <div className="text-sm font-semibold capitalize">{ig.provider} Integration</div>
              <div className="mt-0.5 text-[11px] text-muted-foreground">
                {ig.config?.note || ig.config?.repo || ig.config?.target || ig.config?.channel || "Configurable via environment variables"}
              </div>
            </div>
            <Badge tone={ig.enabled ? "success" : "neutral"}>{ig.enabled ? "Enabled" : "Standby"}</Badge>
          </Card>
        ))}
      </div>
    </div>
  );
}
