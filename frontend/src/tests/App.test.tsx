import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../app/App";
import { ApiClientError, CyberInvestApiClient } from "../services/apiClient";

function makeMockClient(overrides: Partial<CyberInvestApiClient> = {}): CyberInvestApiClient {
  const base = {
    setSessionSignalHandler: vi.fn(),
    clearCsrfToken: vi.fn(),
    getAuditExportUrl: vi.fn().mockReturnValue("http://127.0.0.1:8000/api/v1/admin/audit/export"),
    getBootstrapStatus: vi.fn().mockResolvedValue({ bootstrap_required: false }),
    getSession: vi.fn().mockRejectedValue(new ApiClientError("UNAUTHENTICATED", "Auth required", 401)),
    getHealth: vi.fn().mockResolvedValue({
      status: "ok",
      liveness: "alive",
      readiness: "ready",
      application: "CyberInvest AI",
      version: "0.1.0",
      environment: "test",
      dependencies: {
        database: { status: "connected", detail: "Database connection verified." }
      }
    }),
    login: vi.fn(),
    unlockSession: vi.fn(),
    logout: vi.fn().mockResolvedValue(undefined),
    getIoDashboard: vi.fn().mockResolvedValue({
      officer_username: "io_one",
      officer_display_name: "Officer One",
      role: "IO",
      case_module_status: "ACTIVE",
      evidence_module_status: "NOT_IMPLEMENTED",
      chat_module_status: "NOT_IMPLEMENTED",
      reports_module_status: "NOT_IMPLEMENTED"
    }),
    getCaseDashboard: vi.fn().mockResolvedValue({
      total_cases: 2,
      open_cases: 1,
      under_investigation_cases: 1,
      on_hold_cases: 0,
      closed_cases: 0,
      recent_cases: []
    }),
    listCases: vi.fn().mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 10,
      total_pages: 1
    }),
    listAccounts: vi.fn().mockResolvedValue([]),
    listAuditEvents: vi.fn().mockResolvedValue({
      chain_valid: true,
      checked_count: 1,
      broken_sequence_no: null,
      events: []
    })
  };
  return Object.assign(base, overrides) as unknown as CyberInvestApiClient;
}

describe("CyberInvest AI Auth & Role Interfaces", () => {
  beforeEach(() => {
    globalThis.localStorage.clear();
    globalThis.history.pushState({}, "", "/");
  });

  it("renders login page when unauthenticated, toggles password visibility, and never uses localStorage", async () => {
    const client = makeMockClient({
      login: vi.fn().mockRejectedValue(
        new ApiClientError("INVALID_CREDENTIALS", "Invalid username or password.", 401)
      )
    });

    render(<App client={client} />);

    await waitFor(() => {
      expect(screen.getByText(/Authorized Local Investigation Sign-In/i)).toBeInTheDocument();
    });

    const pwdInput = screen.getByLabelText(/^Password$/i) as HTMLInputElement;
    expect(pwdInput.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(pwdInput.type).toBe("text");

    fireEvent.change(screen.getByLabelText(/Username/i), { target: { value: "io_one" } });
    fireEvent.change(pwdInput, { target: { value: "wrongpass123" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Invalid username or password.");
    });
    expect(globalThis.localStorage.length).toBe(0);
  });

  it("routes IO user to IO dashboard without Admin controls", async () => {
    const client = makeMockClient({
      getSession: vi.fn().mockResolvedValue({
        authenticated: true,
        is_locked: false,
        user: {
          user_id: "u-io",
          username: "io_one",
          display_name: "Officer One",
          role: "IO",
          must_change_password: false
        },
        csrf_token: "csrf-io",
        last_activity_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 3600000).toISOString(),
        inactivity_lock_seconds: 1800
      })
    });

    render(<App client={client} />);

    await waitFor(() => {
      expect(screen.getByText(/Investigating Officer Workspace/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Total Authorized")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Cases$/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Account Management/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Audit Logs/i })).not.toBeInTheDocument();
  });

  it("routes ADMIN user to Admin console without IO investigation navigation", async () => {
    const client = makeMockClient({
      getSession: vi.fn().mockResolvedValue({
        authenticated: true,
        is_locked: false,
        user: {
          user_id: "u-admin",
          username: "admin_one",
          display_name: "Primary Admin",
          role: "ADMIN",
          must_change_password: false
        },
        csrf_token: "csrf-admin",
        last_activity_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 3600000).toISOString(),
        inactivity_lock_seconds: 1800
      })
    });

    render(<App client={client} />);

    await waitFor(() => {
      expect(screen.getByText(/Administrator Overview/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: /Account Management/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Audit Logs/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /IO Dashboard/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Cases$/i })).not.toBeInTheDocument();
  });

  it("renders locked-session screen hiding protected content and unlocks on password re-entry", async () => {
    const unlockMock = vi.fn().mockResolvedValue({
      authenticated: true,
      is_locked: false,
      user: {
        user_id: "u-io",
        username: "io_one",
        display_name: "Officer One",
        role: "IO",
        must_change_password: false
      },
      csrf_token: "csrf-rotated",
      last_activity_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 3600000).toISOString(),
      inactivity_lock_seconds: 1800
    });

    const client = makeMockClient({
      getSession: vi.fn().mockResolvedValue({
        authenticated: true,
        is_locked: true,
        user: {
          user_id: "u-io",
          username: "io_one",
          display_name: "Officer One",
          role: "IO",
          must_change_password: false
        },
        csrf_token: "csrf-locked",
        last_activity_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 3600000).toISOString(),
        inactivity_lock_seconds: 1800
      }),
      unlockSession: unlockMock
    });

    render(<App client={client} />);

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toHaveTextContent("Session Locked");
    });
    expect(screen.queryByText(/Investigating Officer Workspace/i)).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "OfficerStrongPass!2026" }
    });
    fireEvent.click(screen.getByRole("button", { name: /Unlock Session/i }));

    await waitFor(() => {
      expect(screen.getByText(/Investigating Officer Workspace/i)).toBeInTheDocument();
    });
    expect(unlockMock).toHaveBeenCalledWith("OfficerStrongPass!2026");
  });
});
