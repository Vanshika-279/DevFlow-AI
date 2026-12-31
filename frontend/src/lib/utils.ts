import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay}d ago`;
  return d.toLocaleDateString();
}

export function formatDuration(seconds?: number): string {
  if (!seconds) return "0s";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

export function statusTone(status: string): "success" | "warning" | "danger" | "info" | "neutral" {
  const s = (status || "").toLowerCase();
  if (["done", "approved", "passed", "success", "ready", "released", "verified", "merged", "completed", "pass", "full", "healthy"].includes(s)) {
    return "success";
  }
  if (["critical", "failed", "fail", "blocked", "changes_requested", "at risk"].includes(s)) {
    return "danger";
  }
  if (["in_review", "testing", "warning", "warn", "watch", "high", "awaiting_approval", "partial", "candidate", "triaged"].includes(s)) {
    return "warning";
  }
  if (["in_progress", "active", "running", "open", "medium", "planning"].includes(s)) {
    return "info";
  }
  return "neutral";
}
