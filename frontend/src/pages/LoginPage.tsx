import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, CheckCircle2, ShieldCheck, Workflow } from "lucide-react";

import { apiFetch } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import { Button, Card, Input } from "@/components/ui/primitives";

const DEMO_ACCOUNTS = [
  { label: "Org Admin", email: "admin@devflow.ai", name: "Elena Vance" },
  { label: "Project Mgr", email: "pm@devflow.ai", name: "Marcus Chen" },
  { label: "Scrum Master", email: "scrum@devflow.ai", name: "Priya Nair" },
  { label: "Developer", email: "dev@devflow.ai", name: "Lucas Meyer" },
  { label: "QA Engineer", email: "qa@devflow.ai", name: "David Okafor" },
  { label: "Viewer", email: "viewer@devflow.ai", name: "Nora Alvarez" },
];

export function LoginPage() {
  const navigate = useNavigate();
  const setAuth = useAppStore((s) => s.setAuth);

  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("pm@devflow.ai");
  const [password, setPassword] = useState("Password123!");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      if (mode === "login") {
        const res = await apiFetch("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        setAuth(res.access_token, res.refresh_token, res.user);
      } else {
        const res = await apiFetch("/auth/register", {
          method: "POST",
          body: JSON.stringify({
            email,
            password,
            full_name: fullName,
            organization_name: orgName,
          }),
        });
        setAuth(res.access_token, res.refresh_token, res.user);
      }
      navigate("/dashboard");
    } catch (err: any) {
      setError(err.message || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-screen grid-cols-1 lg:grid-cols-2 bg-background">
      {/* Left Brand Panel */}
      <div className="hidden lg:flex flex-col justify-between bg-slate-900 p-12 text-slate-100">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Workflow className="h-5 w-5" />
          </div>
          <div>
            <div className="text-lg font-semibold tracking-tight">DevFlow AI</div>
            <div className="text-xs text-slate-400">Software Engineering Workflow Platform</div>
          </div>
        </div>

        <div className="max-w-md space-y-6">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight text-white">
            From raw requirements to verified releases — orchestrated in one place.
          </h1>
          <p className="text-sm leading-relaxed text-slate-300">
            Unify requirements engineering, Agile sprint planning, pull request reviews, QA traceability,
            defect investigation, CI/CD diagnostics, and release readiness with 11 collaborating LangGraph AI agents.
          </p>
          <div className="space-y-3 pt-2">
            {[
              "End-to-end traceability: REQ → Story → Task → Test → Bug → Release",
              "Human-supervised multi-agent orchestration with approval gates",
              "Strict backend RBAC across 6 engineering roles & isolated project RAG",
            ].map((item) => (
              <div key={item} className="flex items-start gap-2.5 text-sm text-slate-200">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-400">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          PostgreSQL · FastAPI · LangGraph · React · Docker Ready
        </div>
      </div>

      {/* Right Auth Form */}
      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md space-y-6">
          <div className="lg:hidden flex items-center gap-2.5 mb-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-white">
              <Workflow className="h-4 w-4" />
            </div>
            <span className="text-lg font-semibold tracking-tight">DevFlow AI</span>
          </div>

          <div>
            <h2 className="text-2xl font-semibold tracking-tight">
              {mode === "login" ? "Sign in to your workspace" : "Create your organization"}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {mode === "login"
                ? "Enter your credentials or select a seeded demo role below."
                : "Start managing your full software delivery lifecycle."}
            </p>
          </div>

          <Card className="p-6">
            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "register" && (
                <>
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium">Full Name</label>
                    <Input
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Jordan Patel"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium">Organization Name</label>
                    <Input
                      required
                      value={orgName}
                      onChange={(e) => setOrgName(e.target.value)}
                      placeholder="Northstar Labs"
                    />
                  </div>
                </>
              )}
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Work Email</label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Password</label>
                <Input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>

              {error && (
                <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                  {error}
                </div>
              )}

              <Button type="submit" className="w-full" disabled={loading}>
                {loading ? "Signing in..." : mode === "login" ? "Sign in" : "Create workspace"}
                <ArrowRight className="h-4 w-4" />
              </Button>
            </form>

            <div className="mt-4 text-center text-xs text-muted-foreground">
              {mode === "login" ? (
                <>
                  Need a new organization?{" "}
                  <button
                    type="button"
                    onClick={() => {
                      setMode("register");
                      setError(null);
                    }}
                    className="font-medium text-primary hover:underline"
                  >
                    Create account
                  </button>
                </>
              ) : (
                <>
                  Already have an account?{" "}
                  <button
                    type="button"
                    onClick={() => {
                      setMode("login");
                      setError(null);
                    }}
                    className="font-medium text-primary hover:underline"
                  >
                    Sign in
                  </button>
                </>
              )}
            </div>
          </Card>

          {mode === "login" && (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between text-[11px] font-medium text-muted-foreground">
                <span>Demo Seed Accounts (Password: <code className="font-mono">Password123!</code>)</span>
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                  Seeded Data
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.email}
                    type="button"
                    onClick={() => {
                      setEmail(acc.email);
                      setPassword("Password123!");
                    }}
                    className={`rounded-md border px-2.5 py-2 text-left transition-colors ${
                      email === acc.email
                        ? "border-primary bg-accent text-accent-foreground"
                        : "border-border bg-surface hover:bg-muted"
                    }`}
                  >
                    <div className="text-[11px] font-semibold">{acc.label}</div>
                    <div className="truncate text-[10px] text-muted-foreground">{acc.name}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
