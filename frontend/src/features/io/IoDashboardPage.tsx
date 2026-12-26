import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { PlaceholderNotice } from "../../components/PlaceholderNotice";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { CaseDashboardSummary } from "../../types/api";
import { useAuth } from "../auth/AuthContext";
import { CaseStatusBadge } from "../cases/CaseStatusBadge";

export interface IoDashboardPageProps {
  client: CyberInvestApiClient;
}

export const IoDashboardPage: React.FC<IoDashboardPageProps> = ({ client }) => {
  const { user } = useAuth();
  const [dashboard, setDashboard] = useState<CaseDashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    void client
      .getCaseDashboard()
      .then((res) => {
        if (active) {
          setDashboard(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof ApiClientError
              ? err
              : new ApiClientError("IO_LOAD_FAILED", "Failed to load case dashboard.")
          );
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [client]);

  return (
    <>
      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <div>
            <h3 className="panel-title" style={{ marginBottom: "0.2rem" }}>
              Investigating Officer Workspace
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              Officer:{" "}
              <strong>
                {user?.display_name} ({user?.username})
              </strong>{" "}
              | Role: <StatusBadge tone="ok" label={user?.role ?? "IO"} />
            </p>
          </div>
          <div className="toolbar-row">
            <Link className="btn-primary" to="/io/cases/new" style={{ textDecoration: "none" }}>
              New Case
            </Link>
            <Link className="btn" to="/io/cases" style={{ textDecoration: "none" }}>
              Browse Cases
            </Link>
          </div>
        </div>

        {loading ? <p>Loading authorized case counts...</p> : null}
        {error ? <ErrorAlert error={error} /> : null}
        {dashboard ? (
          <table className="data-table">
            <thead>
              <tr>
                <th>Total Authorized</th>
                <th>Open</th>
                <th>Under Investigation</th>
                <th>On Hold</th>
                <th>Closed</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="mono">
                  <strong>{dashboard.total_cases}</strong>
                </td>
                <td className="mono">{dashboard.open_cases}</td>
                <td className="mono">{dashboard.under_investigation_cases}</td>
                <td className="mono">{dashboard.on_hold_cases}</td>
                <td className="mono">{dashboard.closed_cases}</td>
              </tr>
            </tbody>
          </table>
        ) : null}
      </section>

      {dashboard ? (
        <section className="panel">
          <h3 className="panel-title">Recently Accessed Cases</h3>
          <table className="data-table">
            <thead>
              <tr>
                <th>Crime Number</th>
                <th>Station &amp; District</th>
                <th>Status</th>
                <th>Last Accessed</th>
              </tr>
            </thead>
            <tbody>
              {dashboard.recent_cases.length === 0 ? (
                <tr>
                  <td colSpan={4}>No authorized cases recorded yet.</td>
                </tr>
              ) : (
                dashboard.recent_cases.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">
                      <Link to={`/io/cases/${item.id}`}>{item.crime_number}</Link>
                    </td>
                    <td>
                      {item.police_station}, {item.district}
                    </td>
                    <td>
                      <CaseStatusBadge status={item.status} />
                    </td>
                    <td className="mono">{item.last_accessed_at ?? item.last_activity_at}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </section>
      ) : null}

      <PlaceholderNotice
        title="Evidence, Analysis &amp; AI Modules Pending Later Phases"
        description="Case management and strict backend case isolation are active. Evidence folder registration, SHA-256 hashing, deterministic parsers, investigation chat, and report generation belong to upcoming phases."
      />
    </>
  );
};
