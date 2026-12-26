import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { CaseDetail, CaseStatus } from "../../types/api";
import { CaseStatusBadge } from "./CaseStatusBadge";

export interface CaseDetailPageProps {
  client: CyberInvestApiClient;
}

const NEXT_STATUS_OPTIONS: Record<CaseStatus, CaseStatus[]> = {
  OPEN: ["UNDER_INVESTIGATION", "ON_HOLD", "CLOSED"],
  UNDER_INVESTIGATION: ["OPEN", "ON_HOLD", "CLOSED"],
  ON_HOLD: ["OPEN", "UNDER_INVESTIGATION", "CLOSED"],
  CLOSED: []
};

export const CaseDetailPage: React.FC<CaseDetailPageProps> = ({ client }) => {
  const { caseId = "" } = useParams();
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const [editCrimeNo, setEditCrimeNo] = useState("");
  const [editIncidentDate, setEditIncidentDate] = useState("");
  const [editStation, setEditStation] = useState("");
  const [editDistrict, setEditDistrict] = useState("");
  const [editDescription, setEditDescription] = useState("");

  const [statusReason, setStatusReason] = useState("");
  const [reopenReason, setReopenReason] = useState("");
  const [reopenTarget, setReopenTarget] = useState<"OPEN" | "UNDER_INVESTIGATION">("OPEN");

  const hydrateDraft = useCallback((d: CaseDetail) => {
    setEditCrimeNo(d.crime_number);
    setEditIncidentDate(d.incident_date);
    setEditStation(d.police_station);
    setEditDistrict(d.district);
    setEditDescription(d.description);
  }, []);

  useEffect(() => {
    let active = true;
    // Clear previous case state immediately on route switch to prevent stale data leakage.
    setDetail(null);
    setError(null);
    setActionMessage(null);
    setReopenReason("");
    setStatusReason("");
    setLoading(true);

    void client
      .getCaseDetail(caseId)
      .then((res) => {
        if (active) {
          setDetail(res);
          hydrateDraft(res);
        }
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof ApiClientError
              ? err
              : new ApiClientError("CASE_LOAD_FAILED", "Unable to load case details.")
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
  }, [caseId, client, hydrateDraft]);

  const handleUpdate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!detail) return;
    setError(null);
    setActionMessage(null);
    try {
      const updated = await client.updateCase(detail.id, {
        expected_version: detail.version,
        crime_number: editCrimeNo,
        incident_date: editIncidentDate,
        police_station: editStation,
        district: editDistrict,
        description: editDescription
      });
      setDetail(updated);
      hydrateDraft(updated);
      setActionMessage("Case details updated.");
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CASE_UPDATE_FAILED", "Failed to update case.")
      );
    }
  };

  const handleStatusChange = async (newStatus: CaseStatus) => {
    if (!detail) return;
    setError(null);
    setActionMessage(null);
    try {
      const updated = await client.changeCaseStatus(detail.id, {
        expected_version: detail.version,
        new_status: newStatus,
        reason: statusReason.trim() || undefined
      });
      setDetail(updated);
      hydrateDraft(updated);
      setStatusReason("");
      setActionMessage(`Case status updated to ${newStatus}.`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("STATUS_CHANGE_FAILED", "Failed to update status.")
      );
    }
  };

  const handleReopen = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!detail) return;
    setError(null);
    setActionMessage(null);
    try {
      const updated = await client.reopenCase(detail.id, {
        expected_version: detail.version,
        target_status: reopenTarget,
        reason: reopenReason
      });
      setDetail(updated);
      hydrateDraft(updated);
      setReopenReason("");
      setActionMessage(`Case reopened to ${updated.status}.`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("REOPEN_FAILED", "Failed to reopen case.")
      );
    }
  };

  if (loading) {
    return (
      <section className="panel">
        <p>Loading authorized case details...</p>
      </section>
    );
  }

  if (error && !detail) {
    return (
      <section className="panel">
        <ErrorAlert error={error} />
        <div style={{ marginTop: "0.75rem" }}>
          <Link className="btn" to="/io/cases" style={{ textDecoration: "none" }}>
            Back to Cases
          </Link>
        </div>
      </section>
    );
  }

  if (!detail) {
    return null;
  }

  const isClosed = detail.status === "CLOSED";
  const nextStatuses = NEXT_STATUS_OPTIONS[detail.status];

  return (
    <>
      {error ? <ErrorAlert error={error} /> : null}
      {actionMessage ? (
        <div className="success-banner" role="status">
          {actionMessage}
        </div>
      ) : null}

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <div>
            <h3 className="panel-title" style={{ marginBottom: "0.2rem" }}>
              Case {detail.crime_number}
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              {detail.police_station} &bull; {detail.district} &bull; Version {detail.version}
            </p>
          </div>
          <div className="toolbar-row">
            <CaseStatusBadge status={detail.status} />
            <Link
              className="btn-primary"
              to={`/io/cases/${detail.id}/documents`}
              style={{ textDecoration: "none" }}
            >
              Reports & Letters
            </Link>
            <Link
              className="btn-primary"
              to={`/io/cases/${detail.id}/legal`}
              style={{ textDecoration: "none" }}
            >
              Legal References
            </Link>
            <Link
              className="btn-primary"
              to={`/io/cases/${detail.id}/guidance`}
              style={{ textDecoration: "none" }}
            >
              Investigation Guidance
            </Link>
            <Link
              className="btn-primary"
              to={`/io/cases/${detail.id}/analysis`}
              style={{ textDecoration: "none" }}
            >
              Investigation Analysis
            </Link>
            <Link
              className="btn-primary"
              to={`/io/cases/${detail.id}/chat`}
              style={{ textDecoration: "none" }}
            >
              Investigation Chat
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${detail.id}/evidence`}
              style={{ textDecoration: "none" }}
            >
              Evidence Intake
            </Link>
            <Link className="btn" to="/io/cases" style={{ textDecoration: "none" }}>
              All Cases
            </Link>
          </div>
        </div>

        <table className="data-table">
          <tbody>
            <tr>
              <th>Incident Date</th>
              <td className="mono">{detail.incident_date}</td>
              <th>Created By</th>
              <td>
                {detail.created_by_display_name} ({detail.created_by_username})
              </td>
            </tr>
            <tr>
              <th>Created At</th>
              <td className="mono">{detail.created_at}</td>
              <th>Last Modified</th>
              <td className="mono">{detail.updated_at}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h3 className="panel-title">Case Information</h3>
        {isClosed ? (
          <div className="notice-box" style={{ marginBottom: "0.75rem" }}>
            <strong>Closed Case Read-Only</strong>
            <span>This case is CLOSED and cannot be edited until explicitly reopened.</span>
          </div>
        ) : null}

        <form className="form-stack" onSubmit={(e) => void handleUpdate(e)}>
          <div className="grid-two">
            <label className="form-field">
              Crime Number
              <input
                type="text"
                className="input-control"
                value={editCrimeNo}
                onChange={(e) => setEditCrimeNo(e.target.value)}
                disabled={isClosed}
                required
              />
            </label>
            <label className="form-field">
              Incident Date
              <input
                type="date"
                className="input-control"
                value={editIncidentDate}
                onChange={(e) => setEditIncidentDate(e.target.value)}
                disabled={isClosed}
                required
              />
            </label>
            <label className="form-field">
              Police Station
              <input
                type="text"
                className="input-control"
                value={editStation}
                onChange={(e) => setEditStation(e.target.value)}
                disabled={isClosed}
                required
              />
            </label>
            <label className="form-field">
              District
              <input
                type="text"
                className="input-control"
                value={editDistrict}
                onChange={(e) => setEditDistrict(e.target.value)}
                disabled={isClosed}
                required
              />
            </label>
          </div>
          <label className="form-field">
            Description
            <textarea
              className="input-control"
              rows={4}
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
              disabled={isClosed}
              required
            />
          </label>
          {!isClosed ? (
            <div>
              <button type="submit" className="btn-primary">
                Save Changes
              </button>
            </div>
          ) : null}
        </form>
      </section>

      <section className="panel">
        <h3 className="panel-title">Status &amp; Lifecycle Controls</h3>
        {!isClosed ? (
          <div className="form-stack">
            <label className="form-field">
              Optional Status Note
              <input
                type="text"
                className="input-control"
                value={statusReason}
                onChange={(e) => setStatusReason(e.target.value)}
              />
            </label>
            <div className="toolbar-row">
              {nextStatuses.map((st) => (
                <button
                  key={st}
                  type="button"
                  className="btn"
                  onClick={() => void handleStatusChange(st)}
                >
                  Move to {st.replace("_", " ")}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <form className="form-stack" onSubmit={(e) => void handleReopen(e)}>
            <label className="form-field">
              Target Status
              <select
                className="input-control"
                value={reopenTarget}
                onChange={(e) =>
                  setReopenTarget(e.target.value as "OPEN" | "UNDER_INVESTIGATION")
                }
              >
                <option value="OPEN">Open</option>
                <option value="UNDER_INVESTIGATION">Under Investigation</option>
              </select>
            </label>
            <label className="form-field">
              Reopen Reason (mandatory, min 10 characters)
              <input
                type="text"
                className="input-control"
                value={reopenReason}
                onChange={(e) => setReopenReason(e.target.value)}
                required
              />
            </label>
            <div>
              <button type="submit" className="btn-primary">
                Reopen Case
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="panel">
        <h3 className="panel-title">Case Activity History</h3>
        <table className="data-table">
          <thead>
            <tr>
              <th>Event</th>
              <th>Actor</th>
              <th>Summary</th>
              <th>Timestamp</th>
            </tr>
          </thead>
          <tbody>
            {detail.history.map((ev) => (
              <tr key={ev.id}>
                <td className="mono">
                  <StatusBadge tone="neutral" label={ev.event_type} />
                </td>
                <td className="mono">{ev.actor_username}</td>
                <td>{ev.summary}</td>
                <td className="mono">{ev.occurred_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
};
