import React, { useCallback, useEffect, useState } from "react";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { AuditListResponse } from "../../types/api";

export interface AuditLogsPageProps {
  client: CyberInvestApiClient;
}

export const AuditLogsPage: React.FC<AuditLogsPageProps> = ({ client }) => {
  const [data, setData] = useState<AuditListResponse | null>(null);
  const [eventTypeFilter, setEventTypeFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await client.listAuditEvents({
        event_type: eventTypeFilter.trim() || undefined,
        limit: 100
      });
      setData(res);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("AUDIT_LOAD_FAILED", "Failed to load audit events.")
      );
    } finally {
      setLoading(false);
    }
  }, [client, eventTypeFilter]);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  return (
    <section className="panel">
      <h3 className="panel-title">Authentication &amp; Account Audit Log</h3>
      <p className="panel-subtitle">
        Hash-chained operational security events (never contains passwords, hashes, or
        session tokens).
      </p>

      <div className="toolbar-row" style={{ marginBottom: "1rem" }}>
        <input
          type="text"
          className="input-control"
          style={{ maxWidth: "240px" }}
          placeholder="Filter event_type (e.g. LOGIN_FAILED)"
          value={eventTypeFilter}
          onChange={(e) => setEventTypeFilter(e.target.value)}
        />
        <button type="button" className="btn" onClick={() => void loadEvents()}>
          Filter
        </button>
        <a
          className="btn"
          href={client.getAuditExportUrl()}
          target="_blank"
          rel="noreferrer"
          style={{ textDecoration: "none" }}
        >
          Export JSON
        </a>
        {data ? (
          <StatusBadge
            tone={data.chain_valid ? "ok" : "error"}
            label={
              data.chain_valid
                ? `CHAIN VALID (${data.checked_count})`
                : `CHAIN BROKEN AT SEQ ${data.broken_sequence_no}`
            }
          />
        ) : null}
      </div>

      {error ? <ErrorAlert error={error} /> : null}
      {loading ? <p>Loading audit records...</p> : null}

      {data && !loading ? (
        <table className="data-table">
          <thead>
            <tr>
              <th>Seq</th>
              <th>Event</th>
              <th>Result</th>
              <th>Actor Role</th>
              <th>Timestamp</th>
            </tr>
          </thead>
          <tbody>
            {data.events.map((ev) => (
              <tr key={ev.sequence_no}>
                <td className="mono">{ev.sequence_no}</td>
                <td className="mono">{ev.event_type}</td>
                <td>
                  <StatusBadge
                    tone={ev.result === "SUCCESS" ? "ok" : "warn"}
                    label={ev.result}
                  />
                </td>
                <td className="mono">{ev.actor_role}</td>
                <td className="mono">{ev.occurred_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
};
