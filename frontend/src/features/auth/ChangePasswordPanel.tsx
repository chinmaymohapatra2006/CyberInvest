import React, { useState } from "react";

import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import { useAuth } from "./AuthContext";

export interface ChangePasswordPanelProps {
  client: CyberInvestApiClient;
}

export const ChangePasswordPanel: React.FC<ChangePasswordPanelProps> = ({ client }) => {
  const { applySessionResponse } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    if (newPassword !== confirmPassword) {
      setErrorMessage("New password and confirmation do not match.");
      return;
    }

    setSubmitting(true);
    try {
      const updated = await client.changeOwnPassword(currentPassword, newPassword);
      applySessionResponse(updated);
      setSuccessMessage("Password updated and active session rotated.");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Password update failed.");
      }
    } finally {
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setSubmitting(false);
    }
  };

  return (
    <section className="panel">
      <h3 className="panel-title">Change Password</h3>
      <p className="panel-subtitle">
        Minimum 12 characters with mixed classes (or 20+ character passphrase). Changing
        your password invalidates all other active sessions.
      </p>

      {errorMessage ? (
        <div className="error-alert" role="alert">
          {errorMessage}
        </div>
      ) : null}
      {successMessage ? (
        <div className="success-banner" role="status">
          {successMessage}
        </div>
      ) : null}

      <form className="form-stack" onSubmit={(e) => void handleSubmit(e)}>
        <label className="form-field">
          Current Password
          <input
            type="password"
            className="input-control"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            required
          />
        </label>
        <label className="form-field">
          New Password
          <input
            type="password"
            className="input-control"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            required
          />
        </label>
        <label className="form-field">
          Confirm New Password
          <input
            type="password"
            className="input-control"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            required
          />
        </label>
        <div>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Updating..." : "Update Password"}
          </button>
        </div>
      </form>
    </section>
  );
};
