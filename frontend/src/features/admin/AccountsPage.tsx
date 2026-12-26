import React, { useCallback, useEffect, useState } from "react";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { AccountDetailResponse, AccountSummary, UserRole } from "../../types/api";
import { useAuth } from "../auth/AuthContext";

export interface AccountsPageProps {
  client: CyberInvestApiClient;
}

export const AccountsPage: React.FC<AccountsPageProps> = ({ client }) => {
  const { user: currentUser } = useAuth();
  const [accounts, setAccounts] = useState<AccountSummary[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("IO");

  const [selectedDetail, setSelectedDetail] = useState<AccountDetailResponse | null>(null);
  const [reauthPassword, setReauthPassword] = useState("");
  const [resetTempPassword, setResetTempPassword] = useState("");

  const loadAccounts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await client.listAccounts({ search: search.trim() || undefined });
      setAccounts(list);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("ACCOUNTS_LOAD_FAILED", "Failed to load accounts.")
      );
    } finally {
      setLoading(false);
    }
  }, [client, search]);

  useEffect(() => {
    void loadAccounts();
  }, [loadAccounts]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      const created = await client.createAccount({
        username: newUsername,
        display_name: newDisplayName,
        password: newPassword,
        role: newRole,
        require_password_change: true
      });
      setNewUsername("");
      setNewDisplayName("");
      setNewPassword("");
      setStatusMsg(`Created ${created.role} account '${created.username}'.`);
      await loadAccounts();
    } catch (err) {
      setNewPassword("");
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CREATE_FAILED", "Account creation failed.")
      );
    }
  };

  const handleInspect = async (userId: string) => {
    setError(null);
    try {
      const detail = await client.getAccountDetail(userId);
      setSelectedDetail(detail);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("DETAIL_FAILED", "Could not load account details.")
      );
    }
  };

  const handleDeactivate = async (userId: string) => {
    setError(null);
    setStatusMsg(null);
    try {
      await client.deactivateAccount(userId, reauthPassword);
      setReauthPassword("");
      setStatusMsg("Account deactivated and all active sessions revoked.");
      await loadAccounts();
      await handleInspect(userId);
    } catch (err) {
      setReauthPassword("");
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("DEACTIVATE_FAILED", "Deactivation failed.")
      );
    }
  };

  const handleReactivate = async (userId: string) => {
    setError(null);
    setStatusMsg(null);
    try {
      await client.reactivateAccount(userId);
      setStatusMsg("Account reactivated.");
      await loadAccounts();
      await handleInspect(userId);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("REACTIVATE_FAILED", "Reactivation failed.")
      );
    }
  };

  const handleRoleChange = async (userId: string, role: UserRole) => {
    setError(null);
    setStatusMsg(null);
    try {
      await client.changeAccountRole(userId, role, reauthPassword);
      setReauthPassword("");
      setStatusMsg(`Updated role to ${role} and invalidated active sessions.`);
      await loadAccounts();
      await handleInspect(userId);
    } catch (err) {
      setReauthPassword("");
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("ROLE_CHANGE_FAILED", "Role change failed.")
      );
    }
  };

  const handleResetPassword = async (userId: string) => {
    setError(null);
    setStatusMsg(null);
    try {
      await client.resetAccountPassword(userId, resetTempPassword, reauthPassword);
      setResetTempPassword("");
      setReauthPassword("");
      setStatusMsg("Temporary password set; user sessions invalidated.");
      await loadAccounts();
      await handleInspect(userId);
    } catch (err) {
      setResetTempPassword("");
      setReauthPassword("");
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("RESET_FAILED", "Password reset failed.")
      );
    }
  };

  return (
    <>
      {error ? <ErrorAlert error={error} /> : null}
      {statusMsg ? (
        <div className="success-banner" role="status">
          {statusMsg}
        </div>
      ) : null}

      <section className="panel">
        <h3 className="panel-title">Create User Account</h3>
        <form className="form-stack" onSubmit={(e) => void handleCreate(e)}>
          <div className="grid-two">
            <label className="form-field">
              Username
              <input
                type="text"
                className="input-control"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                required
              />
            </label>
            <label className="form-field">
              Display Name
              <input
                type="text"
                className="input-control"
                value={newDisplayName}
                onChange={(e) => setNewDisplayName(e.target.value)}
                required
              />
            </label>
            <label className="form-field">
              Initial Password
              <input
                type="password"
                className="input-control"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
            </label>
            <label className="form-field">
              Role
              <select
                className="input-control"
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as UserRole)}
              >
                <option value="IO">IO (Investigating Officer)</option>
                <option value="ADMIN">ADMIN (Administrator)</option>
              </select>
            </label>
          </div>
          <div>
            <button type="submit" className="btn-primary">
              Create Account
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <h3 className="panel-title">User Accounts</h3>
        <div className="toolbar-row" style={{ marginBottom: "0.75rem" }}>
          <input
            type="search"
            className="input-control"
            style={{ maxWidth: "280px" }}
            placeholder="Search username or display name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search user accounts"
          />
          <button type="button" className="btn" onClick={() => void loadAccounts()}>
            Search
          </button>
        </div>

        {loading ? (
          <p>Loading accounts...</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Username</th>
                <th>Display Name</th>
                <th>Role</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((acc) => (
                <tr key={acc.id}>
                  <td className="mono">{acc.username}</td>
                  <td>{acc.display_name}</td>
                  <td>
                    <StatusBadge tone="neutral" label={acc.role} />
                  </td>
                  <td>
                    <StatusBadge
                      tone={acc.is_active ? "ok" : "error"}
                      label={acc.is_active ? "ACTIVE" : "INACTIVE"}
                    />
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => void handleInspect(acc.id)}
                    >
                      Manage
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {selectedDetail ? (
        <section className="panel">
          <h3 className="panel-title">
            Manage Account: {selectedDetail.account.username}
          </h3>
          <p className="panel-subtitle">
            High-risk operations (deactivate, role change, password reset) require your
            Administrator password below.
          </p>

          <div className="grid-two" style={{ marginBottom: "1rem" }}>
            <label className="form-field">
              Admin Re-Authentication Password
              <input
                type="password"
                className="input-control"
                value={reauthPassword}
                onChange={(e) => setReauthPassword(e.target.value)}
              />
            </label>
            <label className="form-field">
              Temporary Reset Password (for password reset only)
              <input
                type="password"
                className="input-control"
                value={resetTempPassword}
                onChange={(e) => setResetTempPassword(e.target.value)}
              />
            </label>
          </div>

          <div className="toolbar-row" style={{ marginBottom: "1rem" }}>
            {selectedDetail.account.is_active ? (
              <button
                type="button"
                className="btn-danger"
                disabled={selectedDetail.account.id === currentUser?.user_id}
                onClick={() => void handleDeactivate(selectedDetail.account.id)}
              >
                Deactivate Account
              </button>
            ) : (
              <button
                type="button"
                className="btn"
                onClick={() => void handleReactivate(selectedDetail.account.id)}
              >
                Reactivate Account
              </button>
            )}

            <button
              type="button"
              className="btn"
              disabled={selectedDetail.account.id === currentUser?.user_id}
              onClick={() =>
                void handleRoleChange(
                  selectedDetail.account.id,
                  selectedDetail.account.role === "IO" ? "ADMIN" : "IO"
                )
              }
            >
              Switch Role to {selectedDetail.account.role === "IO" ? "ADMIN" : "IO"}
            </button>

            <button
              type="button"
              className="btn"
              onClick={() => void handleResetPassword(selectedDetail.account.id)}
            >
              Reset Password
            </button>
          </div>

          <h4>Account Audit History</h4>
          <table className="data-table">
            <thead>
              <tr>
                <th>Seq</th>
                <th>Event</th>
                <th>Result</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {selectedDetail.history.map((ev) => (
                <tr key={ev.sequence_no}>
                  <td className="mono">{ev.sequence_no}</td>
                  <td className="mono">{ev.event_type}</td>
                  <td>
                    <StatusBadge
                      tone={ev.result === "SUCCESS" ? "ok" : "warn"}
                      label={ev.result}
                    />
                  </td>
                  <td className="mono">{ev.occurred_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
    </>
  );
};
