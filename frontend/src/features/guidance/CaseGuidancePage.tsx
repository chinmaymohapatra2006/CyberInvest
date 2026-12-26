import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiClientError, type CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  GuidanceOverviewResponse,
  GuidancePriority,
  GuidanceQuestionResponse,
  GuidanceQuestionType,
  RecommendationDetailResponse,
  RecommendationStatus
} from "../../types/api";

export interface CaseGuidancePageProps {
  client: CyberInvestApiClient;
}

const QUESTION_OPTIONS: Array<{ value: GuidanceQuestionType; label: string }> = [
  { value: "MISSING_INFORMATION", label: "What information is missing?" },
  { value: "RECORDS_NEEDING_REVIEW", label: "Which records need review?" },
  { value: "NEXT_VERIFICATION_STEPS", label: "What should I verify next?" },
  { value: "RECORD_INCONSISTENCIES", label: "Are there inconsistencies between records?" },
  { value: "UNPROCESSED_FILES", label: "Which evidence files are unprocessed?" },
  { value: "UNVERIFIED_OBSERVATIONS", label: "Which observations need verification?" }
];

function priorityStyle(p: GuidancePriority): React.CSSProperties {
  switch (p) {
    case "CRITICAL":
      return { background: "#fdecea", border: "1px solid #c94a4a", color: "#8c1d18" };
    case "HIGH":
      return { background: "#fff4e5", border: "1px solid #d9822b", color: "#8a4b08" };
    case "MEDIUM":
      return { background: "#e8f0fe", border: "1px solid #2b6cb0", color: "#1a4971" };
    default:
      return { background: "#f0f2f5", border: "1px solid #8a94a6", color: "#4a5568" };
  }
}

export const CaseGuidancePage: React.FC<CaseGuidancePageProps> = ({ client }) => {
  const { caseId = "" } = useParams<{ caseId: string }>();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [overview, setOverview] = useState<GuidanceOverviewResponse | null>(null);
  const [selectedRecDetail, setSelectedRecDetail] =
    useState<RecommendationDetailResponse | null>(null);

  const [focusQuestion, setFocusQuestion] = useState<GuidanceQuestionType>("MISSING_INFORMATION");
  const [questionText, setQuestionText] = useState("");
  const [questionResult, setQuestionResult] = useState<GuidanceQuestionResponse | null>(null);

  const [explanationDrafts, setExplanationDrafts] = useState<Record<string, string>>({});
  const [priorityDrafts, setPriorityDrafts] = useState<Record<string, GuidancePriority>>({});
  const [dqNoteDrafts, setDqNoteDrafts] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const [detailRes, ovRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.getGuidanceOverview(caseId)
      ]);
      setCaseDetail(detailRes);
      setOverview(ovRes);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Failed to load guidance workspace."
      );
    } finally {
      setLoading(false);
    }
  }, [caseId, client]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleRunAssessment = async () => {
    if (!caseId) return;
    setRunning(true);
    setErrorMsg(null);
    try {
      const ov = await client.runGuidanceAssessment(caseId, null);
      setOverview(ov);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Guidance assessment failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleStatusChange = async (
    recId: string,
    status: Exclude<RecommendationStatus, "NEW">
  ) => {
    setErrorMsg(null);
    try {
      const detail = await client.updateRecommendationStatus(
        caseId,
        recId,
        status,
        explanationDrafts[recId] || undefined
      );
      setSelectedRecDetail(detail);
      setOverview(await client.getGuidanceOverview(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Status update failed.");
    }
  };

  const handlePriorityChange = async (recId: string, currentPrio: GuidancePriority) => {
    const newPrio = priorityDrafts[recId] ?? currentPrio;
    const explanation = (explanationDrafts[recId] ?? "").trim();
    if (explanation.length < 3) {
      setErrorMsg("Provide an explanation (min 3 characters) before changing priority.");
      return;
    }
    setErrorMsg(null);
    try {
      const detail = await client.updateRecommendationPriority(caseId, recId, newPrio, explanation);
      setSelectedRecDetail(detail);
      setOverview(await client.getGuidanceOverview(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Priority adjustment failed.");
    }
  };

  const handleInspectHistory = async (recId: string) => {
    setErrorMsg(null);
    try {
      setSelectedRecDetail(await client.getRecommendationDetail(caseId, recId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load history.");
    }
  };

  const handleReviewDq = async (issueId: string) => {
    setErrorMsg(null);
    try {
      await client.reviewInconsistency(
        caseId,
        issueId,
        "VERIFIED",
        dqNoteDrafts[issueId] || undefined
      );
      setOverview(await client.getGuidanceOverview(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Inconsistency review failed.");
    }
  };

  const handleAskQuestion = async (e: React.FormEvent, useText: boolean) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      const ans = await client.askGuidanceQuestion(
        caseId,
        useText ? { question_text: questionText } : { question_type: focusQuestion }
      );
      setQuestionResult(ans);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Question evaluation failed.");
    }
  };

  if (loading && !caseDetail) {
    return (
      <section className="card">
        <p className="muted">Loading deterministic investigation guidance...</p>
      </section>
    );
  }

  const comp = overview?.completeness;

  return (
    <section className="stack">
      <div className="card">
        <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2 style={{ margin: 0 }}>
              Investigation Guidance & Verification Recommendations
              {caseDetail ? ` — ${caseDetail.crime_number}` : ""}
            </h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Rule-based completeness, gap detection, and neutral verification guidance. A
              recommendation is never a finding of guilt and never contacts external organizations.
            </p>
          </div>
          <div className="toolbar-row">
            <button
              type="button"
              className="btn-primary"
              disabled={running}
              onClick={() => void handleRunAssessment()}
            >
              {running ? "Assessing Case..." : "Run Guidance Assessment"}
            </button>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/evidence`}
              style={{ textDecoration: "none" }}
            >
              Open Supporting Evidence
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/analysis`}
              style={{ textDecoration: "none" }}
            >
              Analysis
            </Link>
          </div>
        </div>

        {errorMsg && (
          <div className="error-banner" role="alert" style={{ marginTop: "12px" }}>
            {errorMsg}
          </div>
        )}
      </div>

      {comp && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Case Completeness & Integrity Overview</h3>
          <div className="toolbar-row" style={{ gap: "18px", flexWrap: "wrap" }}>
            <div>
              <strong>Available:</strong>{" "}
              {comp.available_categories.length > 0
                ? comp.available_categories.join(", ")
                : "None yet"}
            </div>
            <div>
              <strong>Missing Categories:</strong>{" "}
              {comp.missing_categories.length > 0 ? comp.missing_categories.join(", ") : "None"}
            </div>
            <div>
              <strong>Files:</strong> {comp.total_inventoried_files} total (
              {comp.unprocessed_files_count} unparsed, {comp.files_needing_ocr_count} awaiting OCR)
            </div>
            <div>
              <strong>Integrity Warnings:</strong> {comp.integrity_warnings_count}
            </div>
            <div>
              <strong>OCR Review Needs:</strong> {comp.ocr_unreviewed_pages} unreviewed (
              {comp.ocr_low_confidence_pages} low-confidence)
            </div>
          </div>
          <p className="muted" style={{ marginTop: "8px", fontSize: "0.85rem" }}>
            {comp.limitations}
          </p>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Structured Investigation Questions</h3>
        <form onSubmit={(e) => void handleAskQuestion(e, false)} className="toolbar-row">
          <select
            aria-label="Structured Investigation Question"
            value={focusQuestion}
            onChange={(e) => setFocusQuestion(e.target.value as GuidanceQuestionType)}
          >
            {QUESTION_OPTIONS.map((q) => (
              <option key={q.value} value={q.value}>
                {q.label}
              </option>
            ))}
          </select>
          <button type="submit" className="btn">
            Ask Structured Question
          </button>
        </form>

        <form
          onSubmit={(e) => void handleAskQuestion(e, true)}
          className="toolbar-row"
          style={{ marginTop: "8px" }}
        >
          <input
            type="text"
            style={{ flex: 1 }}
            value={questionText}
            onChange={(e) => setQuestionText(e.target.value)}
            placeholder="Or enter a deterministic query (unsupported open-ended questions are rejected honestly)"
          />
          <button type="submit" className="btn">
            Submit Query
          </button>
        </form>

        {questionResult && (
          <div
            style={{
              marginTop: "10px",
              padding: "10px",
              borderRadius: "6px",
              border: "1px solid #cbd5e1",
              background: questionResult.supported ? "#f8fafc" : "#fff8e1"
            }}
          >
            <strong>{questionResult.headline}</strong>
            <ul style={{ margin: "6px 0" }}>
              {questionResult.answer_points.map((pt, i) => (
                <li key={i}>{pt}</li>
              ))}
            </ul>
            <small className="muted">{questionResult.limitations}</small>
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>
          Next-Step Verification Recommendations ({overview?.recommendations.length ?? 0})
        </h3>
        {!overview || overview.recommendations.length === 0 ? (
          <p className="muted">
            Run a Guidance Assessment to generate prioritized, provenance-backed verification
            steps.
          </p>
        ) : (
          <div className="stack">
            {overview.recommendations.map((rec) => (
              <article
                key={rec.id}
                style={{
                  border: "1px solid #d5dbe3",
                  borderRadius: "6px",
                  padding: "12px",
                  background: "#fafbfc"
                }}
              >
                <div
                  className="toolbar-row"
                  style={{ justifyContent: "space-between", alignItems: "center" }}
                >
                  <strong>{rec.title}</strong>
                  <div className="toolbar-row">
                    <span
                      style={{
                        ...priorityStyle(rec.priority),
                        padding: "2px 8px",
                        borderRadius: "4px",
                        fontSize: "0.75rem",
                        fontWeight: 600
                      }}
                    >
                      {rec.priority}
                    </span>
                    <span style={{ fontSize: "0.8rem", fontWeight: 600 }}>[{rec.status}]</span>
                  </div>
                </div>

                <p style={{ margin: "6px 0" }}>{rec.description}</p>
                <div className="muted" style={{ fontSize: "0.85rem" }}>
                  <strong>Trigger:</strong> {rec.triggering_observation} •{" "}
                  <strong>Rule:</strong> {rec.rule_id} v{rec.rule_version}
                </div>
                <div className="muted" style={{ fontSize: "0.85rem", marginTop: "3px" }}>
                  <strong>Why:</strong> {rec.reason}
                </div>
                <div className="muted" style={{ fontSize: "0.85rem", marginTop: "3px" }}>
                  <strong>Priority Rationale:</strong> {rec.priority_reason}
                </div>
                <ul style={{ margin: "6px 0", fontSize: "0.85rem" }}>
                  {rec.suggested_steps.map((st, idx) => (
                    <li key={idx}>{st}</li>
                  ))}
                </ul>
                <div className="muted" style={{ fontSize: "0.8rem" }}>
                  <strong>Limitations:</strong> {rec.limitations} ({rec.source_references.length}{" "}
                  source reference(s))
                </div>

                <div className="toolbar-row" style={{ marginTop: "10px", flexWrap: "wrap" }}>
                  <input
                    type="text"
                    placeholder="Add IO review explanation or priority reason"
                    value={explanationDrafts[rec.id] ?? ""}
                    onChange={(e) =>
                      setExplanationDrafts((prev) => ({ ...prev, [rec.id]: e.target.value }))
                    }
                    style={{ minWidth: "240px", flex: 1 }}
                  />
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleStatusChange(rec.id, "REVIEWED")}
                  >
                    Mark Reviewed
                  </button>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => void handleStatusChange(rec.id, "ACCEPTED")}
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleStatusChange(rec.id, "COMPLETED")}
                  >
                    Complete
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleStatusChange(rec.id, "DISMISSED")}
                  >
                    Dismiss
                  </button>
                  <select
                    aria-label={`Priority for ${rec.title}`}
                    value={priorityDrafts[rec.id] ?? rec.priority}
                    onChange={(e) =>
                      setPriorityDrafts((prev) => ({
                        ...prev,
                        [rec.id]: e.target.value as GuidancePriority
                      }))
                    }
                  >
                    <option value="CRITICAL">CRITICAL</option>
                    <option value="HIGH">HIGH</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="LOW">LOW</option>
                  </select>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handlePriorityChange(rec.id, rec.priority)}
                  >
                    Update Priority
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleInspectHistory(rec.id)}
                  >
                    History
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}

        {selectedRecDetail && (
          <div
            style={{
              marginTop: "12px",
              padding: "10px",
              border: "1px solid #cbd5e1",
              borderRadius: "6px"
            }}
          >
            <strong>
              Recommendation History — {selectedRecDetail.recommendation.title}
            </strong>
            <ul style={{ fontSize: "0.84rem", marginTop: "6px" }}>
              {selectedRecDetail.history.map((h) => (
                <li key={h.id}>
                  [{h.event_kind}] Status: {h.previous_status ?? "-"} →{" "}
                  {h.new_status ?? "-"} | Priority: {h.previous_priority ?? "-"} →{" "}
                  {h.new_priority ?? "-"}
                  {h.explanation ? ` — Note: ${h.explanation}` : ""}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>
          Detected Evidence Gaps ({overview?.gaps.length ?? 0})
        </h3>
        {!overview || overview.gaps.length === 0 ? (
          <p className="muted">No open evidence gaps recorded.</p>
        ) : (
          <ul style={{ paddingLeft: "18px" }}>
            {overview.gaps.map((g) => (
              <li key={g.id} style={{ marginBottom: "8px" }}>
                <strong>
                  [{g.gap_code}] ({g.severity}) {g.title}
                </strong>
                <div>{g.description}</div>
                <div className="muted" style={{ fontSize: "0.82rem" }}>
                  Reason: {g.detection_reason} • Suggested: {g.recommended_action} • Refs:{" "}
                  {g.source_references.length}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>
          Data Quality & Cross-Record Contradictions ({overview?.data_quality_issues.length ?? 0})
        </h3>
        {!overview || overview.data_quality_issues.length === 0 ? (
          <p className="muted">No unresolved contradictions or quality issues detected.</p>
        ) : (
          <div className="stack">
            {overview.data_quality_issues.map((dq) => (
              <div
                key={dq.id}
                style={{
                  border: "1px solid #e2e8f0",
                  borderRadius: "6px",
                  padding: "10px"
                }}
              >
                <div className="toolbar-row" style={{ justifyContent: "space-between" }}>
                  <strong>
                    [{dq.issue_type}] {dq.title}
                  </strong>
                  <span>{dq.is_reviewed ? "REVIEWED" : "UNREVIEWED"}</span>
                </div>
                <p style={{ margin: "4px 0" }}>{dq.description}</p>
                <small className="muted">
                  Preserved sources: {dq.conflicting_sources.length} • {dq.limitations}
                </small>
                {!dq.is_reviewed && (
                  <div className="toolbar-row" style={{ marginTop: "8px" }}>
                    <input
                      type="text"
                      placeholder="Review note (preserves original records)"
                      value={dqNoteDrafts[dq.id] ?? ""}
                      onChange={(e) =>
                        setDqNoteDrafts((prev) => ({ ...prev, [dq.id]: e.target.value }))
                      }
                      style={{ flex: 1 }}
                    />
                    <button
                      type="button"
                      className="btn"
                      onClick={() => void handleReviewDq(dq.id)}
                    >
                      Mark Inconsistency Reviewed
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
};
