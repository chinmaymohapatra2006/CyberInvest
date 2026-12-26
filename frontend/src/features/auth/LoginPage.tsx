import React, { useState } from "react";

import { ApiClientError } from "../../services/apiClient";
import { useAuth } from "./AuthContext";

export const LoginPage: React.FC = () => {
  const { login, bootstrapRequired } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);

    const trimmedUser = username.trim();
    if (!trimmedUser || !password) {
      setErrorMessage("Enter both username and password.");
      return;
    }

    setSubmitting(true);
    try {
      await login(trimmedUser, password);
      setPassword("");
    } catch (err) {
      setPassword("");
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Authentication failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-center">
      <div className="auth-card">
        <div>
          <h1 className="brand-title">CyberInvest AI</h1>
          <p className="panel-subtitle">Authorized Local Investigation Sign-In</p>
        </div>

        {bootstrapRequired ? (
          <div className="notice-box" role="note">
            <strong>Initial Administrator Setup Required</strong>
            <span>
              No administrator account exists yet. Run{" "}
              <span className="mono">python -m app.cli bootstrap-admin</span> locally
              before signing in. Public registration is disabled.
            </span>
          </div>
        ) : null}

        {errorMessage ? (
          <div className="error-alert" role="alert">
            {errorMessage}
          </div>
        ) : null}

        <form className="form-stack" onSubmit={(e) => void handleSubmit(e)}>
          <label className="form-field">
            Username
            <input
              type="text"
              className="input-control"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={submitting}
              required
            />
          </label>

          <label className="form-field">
            Password
            <div className="input-row">
              <input
                type={showPassword ? "text" : "password"}
                className="input-control"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
                required
              />
              <button
                type="button"
                className="btn"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
          </label>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </div>
    </div>
  );
};
