import React, { useState } from "react";

import { ApiClientError } from "../../services/apiClient";
import { useAuth } from "./AuthContext";

export const SessionLockScreen: React.FC = () => {
  const { user, unlock, logout } = useAuth();
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleUnlock = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    if (!password) {
      setErrorMessage("Password is required to unlock your session.");
      return;
    }

    setSubmitting(true);
    try {
      await unlock(password);
      setPassword("");
    } catch (err) {
      setPassword("");
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Unlock failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-center">
      <div className="auth-card" role="dialog" aria-labelledby="session-locked-title">
        <div>
          <h1 id="session-locked-title" className="brand-title">
            Session Locked
          </h1>
          <p className="panel-subtitle">
            Locked due to inactivity{user ? ` (${user.username})` : ""}. Re-enter your
            password to resume or sign out.
          </p>
        </div>

        {errorMessage ? (
          <div className="error-alert" role="alert">
            {errorMessage}
          </div>
        ) : null}

        <form className="form-stack" onSubmit={(e) => void handleUnlock(e)}>
          <label className="form-field">
            Password
            <input
              type="password"
              className="input-control"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              required
            />
          </label>

          <div className="toolbar-row">
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Unlocking..." : "Unlock Session"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => void logout()}
              disabled={submitting}
            >
              Sign Out
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
