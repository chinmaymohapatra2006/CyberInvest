import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiClientError, type CyberInvestApiClient } from "../../services/apiClient";
import type {
  AnalysisFinding,
  AnalysisJob,
  AnalysisJobDetailResponse,
  AnalysisParametersInput,
  AnalysisType,
  CaseDetail,
  FindingCategory
} from "../../types/api";

export interface CaseAnalysisPageProps {
  client: CyberInvestApiClient;
}

const ANALYSIS_MODULES: Array<{ value: AnalysisType; label: string; hint: string }> = [
  {
    value: "NUMBER_PROFILE",
    label: "Phone Number Profile (CDR + CAF)",
    hint: "Incoming/outgoing counts, unique contacts, hourly/daily activity, IMEI/IMSI, towers."
  },
  {
    value: "CONTACT_FREQUENCY",
    label: "Contact Frequency Ranking",
    hint: "Ranks frequent counterparties by call count or total duration while preserving single calls."
  },
  {
    value: "TIME_ACTIVITY",
    label: "Time-Based Activity & Gaps",
    hint: "Busiest days/hours, daily boundaries, night-window calls, spikes, and inactivity gaps."
  },
  {
    value: "IMEI_IMSI",
    label: "IMEI & IMSI Device Correlation",
    hint: "Handset/SIM changes, multi-number IMEIs/IMSIs, and CAF activation mismatches."
  },
  {
    value: "CELL_TOWERS",
    label: "Cell Tower Sector Summary",
    hint: "Cell ID frequencies and chronological transitions without fabricating coordinates."
  },
  {
    value: "IPDR_ANALYSIS",
    label: "IPDR Session & NAT Summary",
    hint: "IPv4/IPv6 counts, ports, protocol breakdown, public/private scope, and NAT pairing."
  },
  {
    value: "BANK_ANALYSIS",
    label: "Bank Financial Analysis (Exact Decimal)",
    hint: "Decimal-safe credits/debits, daily totals, repeated counterparties/UPIs, and indicators."
  },
  {
    value: "CDR_BANK_CORRELATION",
    label: "CDR & Bank Temporal Correlation",
    hint: "Calls occurring within a configurable time window around bank transactions."
  },
  {
    value: "IPDR_CASE_CORRELATION",
    label: "IPDR & Case Records Correlation",
    hint: "Links IPDR account references and timestamps against case Bank/CAF/CDR records."
  },
  {
    value: "CROSS_CASE_CORRELATION",
    label: "Authorized Cross-Case Common Identifiers",
    hint: "Finds matching phones, IMEIs, accounts, UPIs, or IPs strictly within your assigned cases."
  }
];

function categoryBadgeStyle(cat: FindingCategory): React.CSSProperties {
  switch (cat) {
    case "POTENTIAL_INDICATOR":
      return { background: "#fff4e5", border: "1px solid #d9822b", color: "#8a4b08" };
    case "DATA_INCONSISTENCY":
      return { background: "#fdecea", border: "1px solid #c94a4a", color: "#8c1d18" };
    case "INSUFFICIENT_DATA":
      return { background: "#f0f2f5", border: "1px solid #8a94a6", color: "#4a5568" };
    case "OBSERVED_FACT":
      return { background: "#e6f4ea", border: "1px solid #2e7d32", color: "#1b5e20" };
    default:
      return { background: "#e8f0fe", border: "1px solid #2b6cb0", color: "#1a4971" };
  }
}

export const CaseAnalysisPage: React.FC<CaseAnalysisPageProps> = ({ client }) => {
  const { caseId = "" } = useParams<{ caseId: string }>();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [jobs, setJobs] = useState<AnalysisJob[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<AnalysisJobDetailResponse | null>(null);

  const [analysisType, setAnalysisType] = useState<AnalysisType>("NUMBER_PROFILE");
  const [targetNumber, setTargetNumber] = useState("");
  const [accountReference, setAccountReference] = useState("");
  const [targetIdentifier, setTargetIdentifier] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [windowMinutes, setWindowMinutes] = useState(30);
  const [nightStartHour, setNightStartHour] = useState(22);
  const [nightEndHour, setNightEndHour] = useState(5);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const [detailRes, jobsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.listAnalysisJobs(caseId)
      ]);
      setCaseDetail(detailRes);
      setJobs(jobsRes);
      if (jobsRes.length > 0 && !selectedDetail) {
        const latest = await client.getAnalysisJobDetail(caseId, jobsRes[0].id);
        setSelectedDetail(latest);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load analysis workspace.");
    } finally {
      setLoading(false);
    }
  }, [caseId, client, selectedDetail]);

  useEffect(() => {
    void loadWorkspace();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId]);

  const handleRunAnalysis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!caseId) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      let result: AnalysisJobDetailResponse;
      if (analysisType === "CROSS_CASE_CORRELATION") {
        result = await client.runCrossCaseCorrelation(caseId, targetIdentifier || undefined);
      } else {
        const params: AnalysisParametersInput = {
          target_number: targetNumber.trim() || null,
          account_reference: accountReference.trim() || null,
          date_from: dateFrom || null,
          date_to: dateTo || null,
          window_minutes: windowMinutes,
          night_start_hour: nightStartHour,
          night_end_hour: nightEndHour
        };
        result = await client.runAnalysisJob(caseId, analysisType, params);
      }
      setSelectedDetail(result);
      const updatedJobs = await client.listAnalysisJobs(caseId);
      setJobs(updatedJobs);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Analysis execution failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectJob = async (jobId: string) => {
    setErrorMsg(null);
    try {
      const detail = await client.getAnalysisJobDetail(caseId, jobId);
      setSelectedDetail(detail);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load job results.");
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setErrorMsg(null);
    try {
      const detail = await client.retryAnalysisJob(caseId, jobId);
      setSelectedDetail(detail);
      setJobs(await client.listAnalysisJobs(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Job retry failed.");
    }
  };

  const handleCancelJob = async (jobId: string) => {
    setErrorMsg(null);
    try {
      await client.cancelAnalysisJob(caseId, jobId);
      setJobs(await client.listAnalysisJobs(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Job cancellation failed.");
    }
  };

  const activeMeta = ANALYSIS_MODULES.find((m) => m.value === analysisType);

  if (loading && !caseDetail) {
    return (
      <section className="card">
        <p className="muted">Loading deterministic analysis workspace...</p>
      </section>
    );
  }

  return (
    <section className="stack">
      <div className="card">
        <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2 style={{ margin: 0 }}>
              Deterministic Investigation Analysis & Correlation
              {caseDetail ? ` — ${caseDetail.crime_number}` : ""}
            </h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Rule-based deterministic computation with strict case isolation, decimal precision,
              and source-record provenance. No AI inference or automated legal conclusions.
            </p>
          </div>
          <div className="toolbar-row">
            <Link className="btn" to={`/io/cases/${caseId}`} style={{ textDecoration: "none" }}>
              Case Overview
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/chat`}
              style={{ textDecoration: "none" }}
            >
              Investigation Chat
            </Link>
          </div>
        </div>

        {errorMsg && (
          <div className="error-banner" role="alert" style={{ marginTop: "12px" }}>
            {errorMsg}
          </div>
        )}
      </div>

      <form className="card" onSubmit={(e) => void handleRunAnalysis(e)}>
        <h3 style={{ marginTop: 0 }}>Run Deterministic Analysis Job</h3>
        <div className="form-grid" style={{ gap: "12px" }}>
          <label>
            <span>Analysis Module</span>
            <select
              aria-label="Analysis Module"
              value={analysisType}
              onChange={(e) => setAnalysisType(e.target.value as AnalysisType)}
            >
              {ANALYSIS_MODULES.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
            {activeMeta && <small className="muted">{activeMeta.hint}</small>}
          </label>

          {analysisType !== "CROSS_CASE_CORRELATION" && (
            <>
              <label>
                <span>Target Phone Number (optional unless Number Profile)</span>
                <input
                  type="text"
                  value={targetNumber}
                  onChange={(e) => setTargetNumber(e.target.value)}
                  placeholder="e.g. +919876543210"
                />
              </label>

              <label>
                <span>Bank Account Reference (optional)</span>
                <input
                  type="text"
                  value={accountReference}
                  onChange={(e) => setAccountReference(e.target.value)}
                  placeholder="e.g. ACCT-1001"
                />
              </label>

              <div className="toolbar-row">
                <label style={{ flex: 1 }}>
                  <span>Date From</span>
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => setDateFrom(e.target.value)}
                  />
                </label>
                <label style={{ flex: 1 }}>
                  <span>Date To</span>
                  <input
                    type="date"
                    value={dateTo}
                    onChange={(e) => setDateTo(e.target.value)}
                  />
                </label>
                <label style={{ flex: 1 }}>
                  <span>Correlation Window (minutes)</span>
                  <input
                    type="number"
                    min={1}
                    max={1440}
                    value={windowMinutes}
                    onChange={(e) => setWindowMinutes(Number(e.target.value) || 30)}
                  />
                </label>
              </div>

              {analysisType === "TIME_ACTIVITY" && (
                <div className="toolbar-row">
                  <label style={{ flex: 1 }}>
                    <span>Night Window Start Hour (UTC)</span>
                    <input
                      type="number"
                      min={0}
                      max={23}
                      value={nightStartHour}
                      onChange={(e) => setNightStartHour(Number(e.target.value) || 0)}
                    />
                  </label>
                  <label style={{ flex: 1 }}>
                    <span>Night Window End Hour (UTC)</span>
                    <input
                      type="number"
                      min={0}
                      max={23}
                      value={nightEndHour}
                      onChange={(e) => setNightEndHour(Number(e.target.value) || 0)}
                    />
                  </label>
                </div>
              )}
            </>
          )}

          {analysisType === "CROSS_CASE_CORRELATION" && (
            <label>
              <span>Filter Identifier (optional — searches strictly across your authorized cases)</span>
              <input
                type="text"
                value={targetIdentifier}
                onChange={(e) => setTargetIdentifier(e.target.value)}
                placeholder="Phone, IMEI, IMSI, Account, UPI ID, or IP"
              />
            </label>
          )}
        </div>

        <div className="toolbar-row" style={{ marginTop: "14px" }}>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Executing Deterministic Analysis..." : "Execute Analysis"}
          </button>
        </div>
      </form>

      {selectedDetail && (
        <div className="card">
          <div className="toolbar-row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ margin: 0 }}>
              Analysis Result — {selectedDetail.job.analysis_type} ({selectedDetail.job.status})
            </h3>
            <span className="muted">
              Algo v{selectedDetail.job.algorithm_version} • {selectedDetail.job.total_input_records}{" "}
              input record(s) • {selectedDetail.job.duration_ms} ms
            </span>
          </div>

          <div className="stack" style={{ marginTop: "12px" }}>
            {selectedDetail.findings.map((finding) => (
              <FindingCard key={finding.id} finding={finding} />
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Case Analysis Job History</h3>
        {jobs.length === 0 ? (
          <p className="muted">No deterministic analysis jobs have been run on this case yet.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Module</th>
                <th>Status</th>
                <th>Records</th>
                <th>Duration</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.id}>
                  <td>
                    <strong>{job.analysis_type}</strong>
                    <div className="muted" style={{ fontSize: "0.8rem" }}>
                      {job.summary_message ?? job.error_detail ?? ""}
                    </div>
                  </td>
                  <td>{job.status}</td>
                  <td>{job.total_input_records}</td>
                  <td>{job.duration_ms} ms</td>
                  <td>
                    <div className="toolbar-row">
                      <button
                        type="button"
                        className="btn"
                        onClick={() => void handleSelectJob(job.id)}
                      >
                        Inspect
                      </button>
                      {(job.status === "QUEUED" || job.status === "RUNNING") && (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => void handleCancelJob(job.id)}
                        >
                          Cancel
                        </button>
                      )}
                      {(job.status === "FAILED" || job.status === "CANCELLED") && (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => void handleRetryJob(job.id)}
                        >
                          Retry
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
};

const FindingCard: React.FC<{ finding: AnalysisFinding }> = ({ finding }) => {
  const hourly = Array.isArray(finding.result_payload.calls_by_hour)
    ? (finding.result_payload.calls_by_hour as Array<{ hour: number; count: number }>)
    : null;
  const maxHourCount = hourly ? Math.max(1, ...hourly.map((h) => h.count)) : 1;

  return (
    <article
      style={{
        border: "1px solid #d5dbe3",
        borderRadius: "6px",
        padding: "12px",
        background: "#fafbfc"
      }}
    >
      <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <strong>{finding.title}</strong>
        <span
          style={{
            ...categoryBadgeStyle(finding.finding_category),
            padding: "2px 8px",
            borderRadius: "4px",
            fontSize: "0.75rem",
            fontWeight: 600
          }}
        >
          {finding.finding_category}
        </span>
      </div>
      <p style={{ margin: "6px 0" }}>{finding.description}</p>
      <div className="muted" style={{ fontSize: "0.85rem" }}>
        <strong>Method:</strong> {finding.method_description}
      </div>
      <div className="muted" style={{ fontSize: "0.85rem", marginTop: "4px" }}>
        <strong>Limitations:</strong> {finding.limitations}
      </div>
      {finding.data_quality_note && (
        <div
          style={{
            marginTop: "6px",
            padding: "6px 8px",
            background: "#fff8e1",
            borderLeft: "3px solid #d9822b",
            fontSize: "0.85rem"
          }}
        >
          <strong>Data Quality Note:</strong> {finding.data_quality_note}
        </div>
      )}

      {hourly && (
        <div style={{ marginTop: "10px" }}>
          <div style={{ fontSize: "0.82rem", fontWeight: 600, marginBottom: "4px" }}>
            Hourly UTC Distribution
          </div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: "3px", height: "54px" }}>
            {hourly.map((h) => (
              <div
                key={h.hour}
                title={`Hour ${String(h.hour).padStart(2, "0")}: ${h.count} call(s)`}
                style={{
                  flex: 1,
                  height: `${Math.max(4, Math.round((h.count / maxHourCount) * 48))}px`,
                  background: h.count > 0 ? "#2b6cb0" : "#e2e8f0"
                }}
              />
            ))}
          </div>
        </div>
      )}

      <details style={{ marginTop: "8px" }}>
        <summary style={{ cursor: "pointer", fontSize: "0.85rem" }}>
          View Structured Payload & Provenance ({finding.source_references.length} ref(s),{" "}
          {finding.input_record_count} input record(s))
        </summary>
        <pre
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            padding: "8px",
            overflowX: "auto",
            fontSize: "0.78rem"
          }}
        >
          {JSON.stringify(finding.result_payload, null, 2)}
        </pre>
        {finding.source_references.length > 0 && (
          <ul style={{ fontSize: "0.8rem", paddingLeft: "18px" }}>
            {finding.source_references.slice(0, 15).map((ref, idx) => (
              <li key={`${ref.record_id}-${idx}`}>
                [{ref.record_type}] {ref.source_filename}
                {ref.row_number !== null ? ` row ${ref.row_number}` : ""}
                {ref.page_number !== null ? ` page ${ref.page_number}` : ""} • sha256:
                <code>{ref.source_sha256 ? `${ref.source_sha256.slice(0, 12)}...` : "missing"}</code>
                {!ref.provenance_verified ? ` (UNSUPPORTED: ${ref.unsupported_reason})` : ""}
              </li>
            ))}
          </ul>
        )}
      </details>
    </article>
  );
};
