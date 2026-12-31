import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface OrgSummary {
  id: string;
  name: string;
  slug: string;
  role: string;
  is_demo?: boolean;
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  job_title?: string;
  skills: string[];
  weekly_capacity_points: number;
  availability_pct: number;
  is_demo?: boolean;
  organizations: OrgSummary[];
}

interface AppState {
  accessToken: string | null;
  refreshToken: string | null;
  user: AuthUser | null;
  activeOrgId: string | null;
  activeProjectId: string | null;
  theme: "light" | "dark";
  sidebarCollapsed: boolean;
  setAuth: (accessToken: string, refreshToken: string, user: AuthUser) => void;
  setUser: (user: AuthUser) => void;
  clearAuth: () => void;
  setActiveOrg: (orgId: string | null) => void;
  setActiveProject: (projectId: string | null) => void;
  toggleTheme: () => void;
  toggleSidebar: () => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      activeOrgId: null,
      activeProjectId: null,
      theme: "light",
      sidebarCollapsed: false,
      setAuth: (accessToken, refreshToken, user) =>
        set((state) => ({
          accessToken,
          refreshToken,
          user,
          activeOrgId:
            state.activeOrgId && user.organizations.some((o) => o.id === state.activeOrgId)
              ? state.activeOrgId
              : user.organizations[0]?.id || null,
        })),
      setUser: (user) => set({ user }),
      clearAuth: () =>
        set({
          accessToken: null,
          refreshToken: null,
          user: null,
          activeOrgId: null,
          activeProjectId: null,
        }),
      setActiveOrg: (activeOrgId) => set({ activeOrgId, activeProjectId: null }),
      setActiveProject: (activeProjectId) => set({ activeProjectId }),
      toggleTheme: () =>
        set((s) => {
          const next = s.theme === "light" ? "dark" : "light";
          document.documentElement.classList.toggle("dark", next === "dark");
          return { theme: next };
        }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
    }),
    {
      name: "devflow-ai-state",
      onRehydrateStorage: () => (state) => {
        if (state?.theme === "dark") {
          document.documentElement.classList.add("dark");
        }
      },
    }
  )
);
