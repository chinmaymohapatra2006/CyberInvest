import React from "react";
import { NavLink } from "react-router-dom";

import { ConnectionBanner } from "../components/ConnectionBanner";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../features/auth/AuthContext";
import type { ApiClientError } from "../services/apiClient";
import type { HealthResponse } from "../types/api";
import type { NavItem } from "../types/navigation";

const ALL_NAV_ITEMS: NavItem[] = [
  { to: "/io", label: "IO Dashboard", roleScope: "IO" },
  { to: "/io/cases", label: "Cases", roleScope: "IO" },
  { to: "/io/cases/new", label: "New Case", roleScope: "IO" },
  { to: "/admin", label: "Admin Dashboard", roleScope: "ADMIN" },
  { to: "/admin/accounts", label: "Account Management", roleScope: "ADMIN" },
  { to: "/admin/audit", label: "Audit Logs", roleScope: "ADMIN" },
  { to: "/password", label: "Change Password", roleScope: "SHARED" },
  { to: "/system", label: "System Status", roleScope: "SHARED" }
];

export interface AppShellProps {
  healthData: HealthResponse | null;
  healthLoading: boolean;
  healthError: ApiClientError | null;
  onRefreshHealth: () => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  healthData,
  healthLoading,
  healthError,
  onRefreshHealth,
  children
}) => {
  const { user, logout } = useAuth();
  const navItems = ALL_NAV_ITEMS.filter(
    (item) => item.roleScope === "SHARED" || item.roleScope === user?.role
  );

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary Navigation">
        <div className="brand-block">
          <h1 className="brand-title">CyberInvest AI</h1>
          <p className="brand-subtitle">Local Investigation Workbench</p>
        </div>

        <nav>
          <ul className="nav-list">
            {navItems.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.to === "/io" || item.to === "/io/cases" || item.to === "/admin"}
                  className={({ isActive }) =>
                    isActive ? "nav-link nav-link--active" : "nav-link"
                  }
                >
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        <div className="sidebar-footer">
          <div>
            User: <strong>{user?.username}</strong>
          </div>
          <div>Role: {user?.role}</div>
        </div>
      </aside>

      <div className="main-column">
        <header className="top-bar">
          <div className="toolbar-row">
            <h2 className="top-bar-title">
              {user?.role === "ADMIN" ? "Administrator Console" : "Investigating Officer Workbench"}
            </h2>
            {user ? <StatusBadge tone="neutral" label={user.role} /> : null}
          </div>

          <div className="toolbar-row">
            <ConnectionBanner
              data={healthData}
              loading={healthLoading}
              error={healthError}
              onRefresh={onRefreshHealth}
            />
            <button type="button" className="btn" onClick={() => void logout()}>
              Sign Out
            </button>
          </div>
        </header>

        <main className="main-content">
          {user?.must_change_password ? (
            <div className="notice-box" role="alert">
              <strong>Password Change Required</strong>
              <span>
                Your account has a temporary or reset password. Please update your password
                under Change Password.
              </span>
            </div>
          ) : null}
          {children}
        </main>
      </div>
    </div>
  );
};
