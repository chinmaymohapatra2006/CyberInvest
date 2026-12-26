import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  OcrCandidateFile,
  OcrCapabilitiesResponse,
  OcrJob,
  OcrLanguageSpec,
  OcrPageListResponse,
  OcrPageResult,
  OcrPageReviewStatus,
  OcrPreprocessingOptions,
  OcrReviewDecision,
  OcrReviewedVersion
} from "../../types/api";

export interface CaseOcrPageProps {
  client: CyberInvestApiClient;
}

export const CaseOcrPage: React.FC<CaseOcrPageProps> = ({ client }) => {
  const { caseId = "" } = useParams();
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [capabilities, setCapabilities] = useState<OcrCapabilitiesResponse | null>(null);
  const [candidates, setCandidates] = useState<OcrCandidateFile[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const [language, setLanguage] = useState<OcrLanguageSpec>("eng");
  const [preOpts, setPreOpts] = useState<OcrPreprocessingOptions>({
    grayscale: true,
    auto_contrast: false,
    denoise: false,
    binarize: false,
    rotate_degrees: 0
  });
  const [confirmOcr, setConfirmOcr] = useState(false);

  const [jobs, setJobs] = useState<OcrJob[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>("");
  const [lowConfOnly, setLowConfOnly] = useState(false);
  const [reviewFilter, setReviewFilter] = useState<OcrPageReviewStatus | "">("");
  const [pagesData, setPagesData] = useState<OcrPageListResponse | null>(null);

  const [activePage, setActivePage] = useState<OcrPageResult | null>(null);
  const [pageVersions, setPageVersions] = useState<OcrReviewedVersion[]>([]);
  const [draftText, setDraftText] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Strict UI isolation: clear all cached case/OCR data when switching cases.
  useEffect(() => {
    setCaseDetail(null);
    setCandidates([]);
    setSelectedIds([]);
    setConfirmOcr(false);
    setJobs([]);
    setSelectedJobId("");
    setPagesData(null);
    setActivePage(null);
    setPageVersions([]);
    setError(null);
    setStatusMsg(null);
  }, [caseId]);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const [detailRes, capRes, candRes, jobsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.getOcrCapabilities(),
        client.listOcrCandidates(caseId),
        client.listOcrJobs(caseId)
      ]);
      setCaseDetail(detailRes);
      setCapabilities(capRes);
      setCandidates(candRes);
      setSelectedIds(
        candRes
          .filter((c) => c.is_selected && c.supported_for_ocr && c.ocr_status_hint === "NEEDS_OCR")
          .map((c) => c.evidence_file_id)
      );
      setJobs(jobsRes);
      if (jobsRes.length > 0 && !selectedJobId) {
        setSelectedJobId(jobsRes[0].id);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_LOAD_FAILED", "Unable to load local OCR workspace.")
      );
    } finally {
      setLoading(false);
    }
  }, [caseId, client, selectedJobId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const loadPages = useCallback(async () => {
    if (!caseId) return;
    try {
      const res = await client.listOcrPages(caseId, {
        job_id: selectedJobId || undefined,
        low_confidence_only: lowConfOnly,
        review_status: reviewFilter || undefined,
        page: 1,
        page_size: 25
      });
      setPagesData(res);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_PAGES_FAILED", "Unable to load OCR page extracts.")
      );
    }
  }, [caseId, client, selectedJobId, lowConfOnly, reviewFilter]);

  useEffect(() => {
    if (!loading) {
      void loadPages();
    }
  }, [loading, loadPages]);

  const activeJob = useMemo(
    () => jobs.find((j) => j.id === selectedJobId) ?? jobs[0] ?? null,
    [jobs, selectedJobId]
  );

  useEffect(() => {
    if (!activeJob || (activeJob.status !== "QUEUED" && activeJob.status !== "RUNNING")) {
      return;
    }
    const timer = window.setInterval(() => {
      void client
        .getOcrJob(caseId, activeJob.id)
        .then((updated) => {
          setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
          if (updated.status !== "QUEUED" && updated.status !== "RUNNING") {
            void loadPages();
          }
        })
        .catch(() => {});
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeJob, caseId, client, loadPages]);

  const selectedLangOption = useMemo(
    () => capabilities?.languages.find((l) => l.code === language) ?? null,
    [capabilities, language]
  );

  const handleToggleFile = (fileId: string) => {
    setSelectedIds((prev) =>
      prev.includes(fileId) ? prev.filter((id) => id !== fileId) : [...prev, fileId]
    );
  };

  const handleStartOcr = async () => {
    if (selectedIds.length === 0 || !confirmOcr) return;
    setSubmitting(true);
    setError(null);
    setStatusMsg(null);
    try {
      const job = await client.startOcrJob(caseId, {
        evidence_file_ids: selectedIds,
        languages: language,
        preprocessing: preOpts,
        confirm_ocr: true,
        run_async: true
      });
      setJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
      setSelectedJobId(job.id);
      setConfirmOcr(false);
      setStatusMsg(`Local OCR job ${job.id.slice(0, 8)} initiated (${job.status}).`);
      await loadPages();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_START_FAILED", "Unable to start local OCR job.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelJob = async (jobId: string) => {
    setError(null);
    try {
      const updated = await client.cancelOcrJob(caseId, jobId);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      setStatusMsg(`OCR cancellation requested for job ${jobId.slice(0, 8)}.`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_CANCEL_FAILED", "Unable to cancel OCR job.")
      );
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setError(null);
    try {
      const updated = await client.retryOcrJob(caseId, jobId, false);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      setStatusMsg(`OCR retry completed with status ${updated.status}.`);
      await loadPages();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_RETRY_FAILED", "Unable to retry OCR job.")
      );
    }
  };

  const handleOpenPageReview = async (page: OcrPageResult) => {
    setActivePage(page);
    setDraftText(page.latest_reviewed_text ?? page.extracted_text);
    setReviewNotes(page.review_notes ?? "");
    try {
      const vers = await client.listOcrPageVersions(caseId, page.id);
      setPageVersions(vers);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_VERSIONS_FAILED", "Unable to load reviewed versions.")
      );
    }
  };

  const handleSubmitReview = async (decision: OcrReviewDecision) => {
    if (!activePage) return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await client.reviewOcrPage(caseId, activePage.id, {
        decision,
        reviewed_text: decision === "CORRECTED" ? draftText : undefined,
        review_notes: reviewNotes || undefined
      });
      setActivePage(updated);
      setPagesData((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) => (item.id === updated.id ? updated : item))
            }
          : prev
      );
      const vers = await client.listOcrPageVersions(caseId, updated.id);
      setPageVersions(vers);
      setStatusMsg(
        `Recorded IO review (${decision}) for ${updated.source_filename} page ${updated.page_number}.`
      );
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("OCR_REVIEW_FAILED", "Unable to record OCR review decision.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !caseDetail) {
    return (
      <section className="panel">
        <p>Loading local offline OCR workspace / உள்ளூர் OCR பக்கம் ஏற்றப்படுகிறது...</p>
      </section>
    );
  }

  return (
    <>
      {error ? <ErrorAlert error={error} /> : null}
      {statusMsg ? (
        <div className="success-banner" role="status">
          {statusMsg}
        </div>
      ) : null}

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <div>
            <h3 className="panel-title" style={{ marginBottom: "0.2rem" }}>
              Local Offline OCR / உள்ளூர் OCR பிரித்தெடுத்தல் — {caseDetail?.crime_number ?? caseId}
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              CPU-only offline OCR with page-level confidence review. Original evidence files remain
              untouched and are SHA-256 verified before extraction.
            </p>
          </div>
          <div className="toolbar-row">
            <Link className="btn" to={`/io/cases/${caseId}/evidence`} style={{ textDecoration: "none" }}>
              Evidence Intake
            </Link>
            <Link className="btn" to={`/io/cases/${caseId}/processing`} style={{ textDecoration: "none" }}>
              Structured Processing
            </Link>
          </div>
        </div>

        {capabilities ? (
          <div className="notice-box" style={{ marginBottom: "0.75rem" }}>
            <div className="toolbar-row" style={{ gap: "0.75rem" }}>
              <StatusBadge
                tone={capabilities.engine_available ? "ok" : "error"}
                label={
                  capabilities.engine_available
                    ? `${capabilities.engine_name} v${capabilities.engine_version ?? "?"} (${capabilities.license_name})`
                    : "OCR ENGINE UNAVAILABLE"
                }
              />
              <span>
                Installed packs: {capabilities.installed_packs.join(", ") || "None detected"}
              </span>
              <span>
                Low-confidence threshold: &lt; {capabilities.low_confidence_threshold}%
              </span>
            </div>
            {capabilities.install_guidance ? (
              <div style={{ marginTop: "0.4rem", fontSize: "0.85rem", color: "#8d2b0b" }}>
                <strong>Offline Language/Engine Notice:</strong> {capabilities.install_guidance}
              </div>
            ) : null}
          </div>
        ) : null}

        <h4>1. Scanned PDFs &amp; Image Candidates (NEEDS_OCR / ஆவணத் தேர்வு)</h4>
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Run OCR</th>
                <th>Filename</th>
                <th>Format &amp; Capability</th>
                <th>Classification</th>
                <th>Integrity</th>
                <th>OCR Status Hint</th>
                <th>Selected</th>
              </tr>
            </thead>
            <tbody>
              {candidates.length === 0 ? (
                <tr>
                  <td colSpan={7}>No inventoried files found in this case.</td>
                </tr>
              ) : (
                candidates.map((item) => (
                  <tr key={item.evidence_file_id}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Select ${item.filename} for OCR`}
                        checked={selectedIds.includes(item.evidence_file_id)}
                        disabled={!item.is_selected || !item.supported_for_ocr}
                        onChange={() => handleToggleFile(item.evidence_file_id)}
                      />
                    </td>
                    <td>
                      <div>{item.filename}</div>
                      <div className="mono" style={{ fontSize: "0.75rem", color: "#52606d" }}>
                        {item.relative_path}
                      </div>
                    </td>
                    <td>
                      {item.detected_category}
                      {item.pdf_text_capability ? (
                        <div style={{ fontSize: "0.75rem", color: "#52606d" }}>
                          {item.pdf_text_capability}
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <StatusBadge tone="neutral" label={item.classification} />
                    </td>
                    <td>
                      <StatusBadge
                        tone={item.integrity_status === "MATCH" ? "ok" : "error"}
                        label={item.integrity_status}
                      />
                    </td>
                    <td>
                      <StatusBadge
                        tone={item.ocr_status_hint === "NEEDS_OCR" ? "warn" : "neutral"}
                        label={item.ocr_status_hint}
                      />
                      <div style={{ fontSize: "0.75rem", color: "#52606d" }}>{item.reason}</div>
                    </td>
                    <td>{item.is_selected ? "Yes" : "Select in Intake"}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="notice-box" style={{ marginTop: "0.85rem" }}>
          <div className="toolbar-row" style={{ gap: "1rem", marginBottom: "0.5rem" }}>
            <label htmlFor="ocr-language-select">
              <strong>OCR Language / மொழி:</strong>
            </label>
            <select
              id="ocr-language-select"
              value={language}
              onChange={(e) => setLanguage(e.target.value as OcrLanguageSpec)}
            >
              {(capabilities?.languages ?? []).map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.display_name} {opt.available ? "" : "[MISSING PACK]"}
                </option>
              ))}
              {!capabilities ? <option value="eng">English (eng)</option> : null}
            </select>
            {selectedLangOption && !selectedLangOption.available ? (
              <StatusBadge tone="error" label={selectedLangOption.detail} />
            ) : null}
          </div>

          <div className="toolbar-row" style={{ gap: "1rem", marginBottom: "0.5rem" }}>
            <span>
              <strong>Optional Working-Copy Preprocessing:</strong>
            </span>
            <label>
              <input
                type="checkbox"
                checked={preOpts.grayscale}
                onChange={(e) => setPreOpts((p) => ({ ...p, grayscale: e.target.checked }))}
              />{" "}
              Grayscale
            </label>
            <label>
              <input
                type="checkbox"
                checked={preOpts.auto_contrast}
                onChange={(e) => setPreOpts((p) => ({ ...p, auto_contrast: e.target.checked }))}
              />{" "}
              Auto-contrast
            </label>
            <label>
              <input
                type="checkbox"
                checked={preOpts.denoise}
                onChange={(e) => setPreOpts((p) => ({ ...p, denoise: e.target.checked }))}
              />{" "}
              Median denoise
            </label>
            <label>
              <input
                type="checkbox"
                checked={preOpts.binarize}
                onChange={(e) => setPreOpts((p) => ({ ...p, binarize: e.target.checked }))}
              />{" "}
              Binarize
            </label>
          </div>

          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
            <input
              type="checkbox"
              checked={confirmOcr}
              onChange={(e) => setConfirmOcr(e.target.checked)}
            />
            <span>
              I confirm offline OCR processing of the selected files. Originals stay read-only and
              low-confidence extracts require explicit IO verification.
            </span>
          </label>
          <div style={{ marginTop: "0.6rem" }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={
                submitting ||
                !confirmOcr ||
                selectedIds.length === 0 ||
                Boolean(selectedLangOption && !selectedLangOption.available)
              }
              onClick={() => void handleStartOcr()}
            >
              Start Local OCR ({selectedIds.length} files)
            </button>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.6rem" }}>
          <h3 className="panel-title" style={{ marginBottom: 0 }}>
            2. OCR Jobs &amp; Progress / OCR பணிகள்
          </h3>
          <div className="toolbar-row">
            <select
              aria-label="Filter by OCR job"
              value={selectedJobId}
              onChange={(e) => setSelectedJobId(e.target.value)}
            >
              <option value="">All OCR Jobs</option>
              {jobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.id.slice(0, 8)} — {job.status} ({job.requested_languages}, {job.processed_pages}/
                  {job.total_pages} pages)
                </option>
              ))}
            </select>
            <button type="button" className="btn" onClick={() => void loadWorkspace()}>
              Refresh
            </button>
          </div>
        </div>

        {activeJob ? (
          <div>
            <div className="toolbar-row" style={{ gap: "1rem", marginBottom: "0.5rem" }}>
              <StatusBadge
                tone={
                  activeJob.status === "COMPLETED"
                    ? "ok"
                    : activeJob.status === "FAILED" || activeJob.status === "CANCELLED"
                      ? "error"
                      : "warn"
                }
                label={activeJob.status}
              />
              <span>Engine: {activeJob.ocr_engine_name} v{activeJob.ocr_engine_version}</span>
              <span>Languages: {activeJob.requested_languages}</span>
              <span>
                Pages: {activeJob.processed_pages}/{activeJob.total_pages} (low conf:{" "}
                {activeJob.low_confidence_pages}, failed: {activeJob.failed_pages})
              </span>
              {activeJob.status === "QUEUED" || activeJob.status === "RUNNING" ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleCancelJob(activeJob.id)}
                >
                  Cancel OCR
                </button>
              ) : null}
              {activeJob.status === "COMPLETED_WITH_WARNINGS" ||
              activeJob.status === "FAILED" ||
              activeJob.status === "CANCELLED" ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleRetryJob(activeJob.id)}
                >
                  Retry Incomplete Pages
                </button>
              ) : null}
            </div>
            {activeJob.summary_message ? (
              <p className="panel-subtitle">{activeJob.summary_message}</p>
            ) : null}
          </div>
        ) : (
          <p>No local OCR jobs have been executed for this case yet.</p>
        )}
      </section>

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <h3 className="panel-title" style={{ marginBottom: 0 }}>
            3. Page Results &amp; Confidence Review / பக்க முடிவுகள் &amp; மதிப்பாய்வு
          </h3>
          <div className="toolbar-row">
            <label>
              <input
                type="checkbox"
                checked={lowConfOnly}
                onChange={(e) => setLowConfOnly(e.target.checked)}
              />{" "}
              Low-confidence only
            </label>
            <select
              aria-label="Filter by review status"
              value={reviewFilter}
              onChange={(e) => setReviewFilter(e.target.value as OcrPageReviewStatus | "")}
            >
              <option value="">All Review States</option>
              <option value="PENDING_REVIEW">PENDING_REVIEW</option>
              <option value="UNREVIEWED">UNREVIEWED</option>
              <option value="ACCEPTED">ACCEPTED</option>
              <option value="REJECTED">REJECTED</option>
            </select>
          </div>
        </div>

        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Source &amp; Page</th>
                <th>Label &amp; Confidence</th>
                <th>Review Status</th>
                <th>Extract Preview</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {!pagesData || pagesData.items.length === 0 ? (
                <tr>
                  <td colSpan={5}>No OCR page results match the current filters.</td>
                </tr>
              ) : (
                pagesData.items.map((pg) => (
                  <tr key={pg.id}>
                    <td>
                      <div>{pg.source_filename}</div>
                      <div className="mono" style={{ fontSize: "0.75rem", color: "#52606d" }}>
                        Page {pg.page_number} | SHA {pg.source_sha256.slice(0, 10)}...
                      </div>
                    </td>
                    <td>
                      <StatusBadge tone="warn" label={pg.output_label} />
                      <div className="mono" style={{ marginTop: "0.25rem", fontSize: "0.8rem" }}>
                        Conf: {pg.confidence_score !== null ? `${pg.confidence_score}%` : "N/A"}{" "}
                        {pg.is_low_confidence ? "(LOW CONFIDENCE)" : ""}
                      </div>
                    </td>
                    <td>
                      <StatusBadge
                        tone={
                          pg.review_status === "ACCEPTED"
                            ? "ok"
                            : pg.review_status === "REJECTED"
                              ? "error"
                              : "warn"
                        }
                        label={pg.review_status}
                      />
                      {pg.reviewed_version_count > 0 ? (
                        <div style={{ fontSize: "0.75rem" }}>
                          Versions: {pg.reviewed_version_count}
                        </div>
                      ) : null}
                    </td>
                    <td style={{ maxWidth: "24rem", whiteSpace: "pre-wrap", fontSize: "0.82rem" }}>
                      {pg.error_detail
                        ? `ERROR: ${pg.error_detail}`
                        : (pg.latest_reviewed_text ?? pg.extracted_text).slice(0, 180) || "(empty)"}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => void handleOpenPageReview(pg)}
                      >
                        Review / Edit
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {activePage ? (
        <section className="panel">
          <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.6rem" }}>
            <h3 className="panel-title" style={{ marginBottom: 0 }}>
              {activePage.output_label} — {activePage.source_filename} (Page {activePage.page_number})
            </h3>
            <button type="button" className="btn" onClick={() => setActivePage(null)}>
              Close Review
            </button>
          </div>
          <p className="panel-subtitle">
            Original OCR Confidence:{" "}
            <strong>
              {activePage.confidence_score !== null ? `${activePage.confidence_score}%` : "N/A"}
            </strong>{" "}
            | Engine: {activePage.ocr_engine_name} v{activePage.ocr_engine_version} ({activePage.language_config})
            | Source SHA-256: <span className="mono">{activePage.source_sha256.slice(0, 16)}...</span>
          </p>

          <div style={{ display: "grid", gap: "0.75rem" }}>
            <div>
              <strong>Original OCR Text (Immutable / அசல் OCR உரை):</strong>
              <pre
                className="mono"
                style={{
                  background: "#f8fafc",
                  padding: "0.6rem",
                  border: "1px solid #d9e2ec",
                  whiteSpace: "pre-wrap"
                }}
              >
                {activePage.extracted_text || "(no recognized text)"}
              </pre>
            </div>

            <div>
              <label htmlFor="ocr-reviewed-text">
                <strong>Reviewed / Corrected Text (creates new reviewed version):</strong>
              </label>
              <textarea
                id="ocr-reviewed-text"
                rows={5}
                style={{ width: "100%", marginTop: "0.3rem" }}
                value={draftText}
                onChange={(e) => setDraftText(e.target.value)}
              />
            </div>

            <div>
              <label htmlFor="ocr-review-notes">Review Notes:</label>
              <input
                id="ocr-review-notes"
                type="text"
                style={{ width: "100%", marginTop: "0.25rem" }}
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
              />
            </div>

            <div className="toolbar-row">
              <button
                type="button"
                className="btn btn-primary"
                disabled={submitting}
                onClick={() => void handleSubmitReview("ACCEPTED")}
              >
                Accept OCR Extract
              </button>
              <button
                type="button"
                className="btn"
                disabled={submitting || !draftText.trim()}
                onClick={() => void handleSubmitReview("CORRECTED")}
              >
                Save Corrected Version
              </button>
              <button
                type="button"
                className="btn"
                disabled={submitting}
                onClick={() => void handleSubmitReview("REJECTED")}
              >
                Reject Page Extract
              </button>
            </div>

            {pageVersions.length > 0 ? (
              <div>
                <strong>Reviewed Versions History:</strong>
                <ul>
                  {pageVersions.map((ver) => (
                    <li key={ver.id} style={{ fontSize: "0.82rem" }}>
                      v{ver.version_number} — {ver.decision} ({ver.created_at}) [Original conf:{" "}
                      {ver.original_confidence_score ?? "N/A"}%] {ver.review_notes ?? ""}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}
    </>
  );
};
