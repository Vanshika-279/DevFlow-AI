import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { useAppStore } from "@/store/useAppStore";
import { AppShell } from "@/components/layout/AppShell";
import { LoginPage } from "@/pages/LoginPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { RequirementsPage } from "@/pages/RequirementsPage";
import { TraceabilityPage } from "@/pages/TraceabilityPage";
import { AgilePage } from "@/pages/AgilePage";
import { AICenterPage } from "@/pages/AICenterPage";
import { CodeReviewPage } from "@/pages/CodeReviewPage";
import { TestingPage } from "@/pages/TestingPage";
import { BugsPage } from "@/pages/BugsPage";
import { CicdPage } from "@/pages/CicdPage";
import { ReleasesPage } from "@/pages/ReleasesPage";
import { SettingsPage } from "@/pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const token = useAppStore((s) => s.accessToken);
  if (!token) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <AppShell />
              </ProtectedRoute>
            }
          >
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="projects" element={<ProjectsPage />} />
            <Route path="requirements" element={<RequirementsPage />} />
            <Route path="traceability" element={<TraceabilityPage />} />
            <Route path="agile" element={<AgilePage />} />
            <Route path="ai-center" element={<AICenterPage />} />
            <Route path="code-review" element={<CodeReviewPage />} />
            <Route path="testing" element={<TestingPage />} />
            <Route path="bugs" element={<BugsPage />} />
            <Route path="cicd" element={<CicdPage />} />
            <Route path="releases" element={<ReleasesPage />} />
            <Route path="analytics" element={<DashboardPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
