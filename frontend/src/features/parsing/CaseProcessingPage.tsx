import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  EvidenceClassification,
  EvidenceFile,
  MappingPreviewResponse,
  ParsedRecordListResponse,
  ProcessingJob,
  RejectedRecordListResponse,
  ValidationOutcome
} from "../../types/api";

export interface CaseProcessingPageProps {
  client: CyberInvestApiClient;
}

const CANONICAL_FIELDS: Record<Exclude<EvidenceClassification, "OTHER">, string[]> = {
  CDR: [
    "calling_number",
    "called_number",
    "call_date",
    "call_time",
    "call_timestamp",
    "duration_seconds",
    "call_type",
    "imei",
    "imsi",
    "cell_id",
    "tower_location"
  ],
  IPDR: [
    "source_ip",
    "destination_ip",
    "source_port",
    "destination_port",
    "protocol",
    "session_start",
    "session_end",
    "data_volume_bytes",
    "public_ip",
    "private_ip",
    "nat_info",
    "account_reference"
  ],
  CAF: [
    "subscriber_name",
    "father_or_spouse_name",
    "dob",
    "address",
    "id_type",
    "id_number",
    "mobile_number",
    "sim_number",
    "iccid",
    "imei_at_activation",
    "activation_date",
    "operator_name",
    "circle_name"
  ],
  BANK: [
    "txn_date",
    "txn_time",
    "narration",
    "debit_amount",
    "credit_amount",
    "amount",
    "dr_cr_indicator",
    "balance",
    "currency",
    "txn_mode",
    "counterparty_name",
    "account_reference",
    "upi_id",
    "utr_reference"
  ]
};

export const CaseProcessingPage: React.FC<CaseProcessingPageProps> = ({ client }) => {
  const { caseId = "" } = useParams();
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [files, setFiles] = useState<EvidenceFile[]>([]);
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [confirmProcessing, setConfirmProcessing] = useState(false);

  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>("");

  // Column mapping preview / override state
  const [mappingFile, setMappingFile] = useState<EvidenceFile | null>(null);
  const [mappingPreview, setMappingPreview] = useState<MappingPreviewResponse | null>(null);
  const [headerRowIndex, setHeaderRowIndex] = useState<number>(1);
  const [draftMappings, setDraftMappings] = useState<Record<string, string>>({});

  // Parsed & rejected record review state
  const [activeTab, setActiveTab] = useState<"records" | "rejected">("records");
  const [recordCategory, setRecordCategory] = useState<Exclude<EvidenceClassification, "OTHER">>("CDR");
  const [outcomeFilter, setOutcomeFilter] = useState<ValidationOutcome | "">("");
  const [recordsPage, setRecordsPage] = useState(1);
  const [parsedRecords, setParsedRecords] = useState<ParsedRecordListResponse | null>(null);
  const [rejectedRecords, setRejectedRecords] = useState<RejectedRecordListResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Strict UI isolation: clear cached case-specific state when switching cases.
  useEffect(() => {
    setCaseDetail(null);
    setFiles([]);
    setCheckedIds([]);
    setConfirmProcessing(false);
    setJobs([]);
    setSelectedJobId("");
    setMappingFile(null);
    setMappingPreview(null);
    setParsedRecords(null);
    setRejectedRecords(null);
    setError(null);
    setStatusMsg(null);
  }, [caseId]);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const [detailRes, evidenceRes, jobsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.listEvidenceFiles(caseId, { page: 1, page_size: 100 }),
        client.listProcessingJobs(caseId)
      ]);
      setCaseDetail(detailRes);
      const selectedFiles = evidenceRes.items.filter((f) => f.is_selected);
      setFiles(evidenceRes.items);
      setCheckedIds(selectedFiles.map((f) => f.id));
      setJobs(jobsRes);
      if (jobsRes.length > 0 && !selectedJobId) {
        setSelectedJobId(jobsRes[0].id);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("PROCESSING_LOAD_FAILED", "Unable to load processing workspace.")
      );
    } finally {
      setLoading(false);
    }
  }, [client, caseId, selectedJobId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const loadReviewData = useCallback(async () => {
    if (!caseId) return;
    try {
      if (activeTab === "records") {
        const res = await client.listParsedRecords(caseId, {
          category: recordCategory,
          job_id: selectedJobId || undefined,
          outcome: outcomeFilter || undefined,
          page: recordsPage,
          page_size: 20
        });
        setParsedRecords(res);
      } else {
        const res = await client.listRejectedRecords(caseId, {
          job_id: selectedJobId || undefined,
          page: recordsPage,
          page_size: 20
        });
        setRejectedRecords(res);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("RECORD_REVIEW_FAILED", "Unable to load parsed records.")
      );
    }
  }, [client, caseId, activeTab, recordCategory, selectedJobId, outcomeFilter, recordsPage]);

  useEffect(() => {
    if (!loading) {
      void loadReviewData();
    }
  }, [loading, loadReviewData]);

  const activeJob = useMemo(
    () => jobs.find((j) => j.id === selectedJobId) ?? jobs[0] ?? null,
    [jobs, selectedJobId]
  );

  // Poll active running/queued job lightly while viewing.
  useEffect(() => {
    if (!activeJob || (activeJob.status !== "QUEUED" && activeJob.status !== "RUNNING")) {
      return;
    }
    const timer = window.setInterval(() => {
      void client
        .getProcessingJob(caseId, activeJob.id)
        .then((updated) => {
          setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
          if (updated.status !== "QUEUED" && updated.status !== "RUNNING") {
            void loadReviewData();
          }
        })
        .catch(() => {});
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeJob, caseId, client, loadReviewData]);

  const handleToggleFile = (fileId: string) => {
    setCheckedIds((prev) =>
      prev.includes(fileId) ? prev.filter((id) => id !== fileId) : [...prev, fileId]
    );
  };

  const handlePreviewMapping = async (file: EvidenceFile) => {
    setError(null);
    setStatusMsg(null);
    try {
      const preview = await client.previewColumnMapping(caseId, file.id);
      setMappingFile(file);
      setMappingPreview(preview);
      setHeaderRowIndex(preview.header_row_index);
      setDraftMappings(preview.saved_mappings ?? preview.suggested_mappings ?? {});
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("MAPPING_PREVIEW_FAILED", "Unable to preview column mapping.")
      );
    }
  };

  const handleSaveMapping = async () => {
    if (!mappingFile) return;
    setSubmitting(true);
    setError(null);
    try {
      const saved = await client.saveColumnMapping(caseId, mappingFile.id, {
        header_row_index: headerRowIndex,
        mappings: draftMappings
      });
      setStatusMsg(
        `Saved confirmed column mapping v${saved.mapping_version} for ${mappingFile.filename}.`
      );
      setMappingPreview((prev) =>
        prev
          ? {
              ...prev,
              saved_mapping_id: saved.id,
              saved_mapping_version: saved.mapping_version,
              saved_mappings: saved.mappings
            }
          : prev
      );
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("MAPPING_SAVE_FAILED", "Unable to save column mapping.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleStartProcessing = async () => {
    if (checkedIds.length === 0 || !confirmProcessing) return;
    setSubmitting(true);
    setError(null);
    setStatusMsg(null);
    try {
      const job = await client.startProcessingJob(caseId, {
        evidence_file_ids: checkedIds,
        confirm_processing: true,
        run_async: true
      });
      setJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
      setSelectedJobId(job.id);
      setConfirmProcessing(false);
      setStatusMsg(`Processing job ${job.id.slice(0, 8)} initiated with status ${job.status}.`);
      await loadReviewData();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("PROCESSING_START_FAILED", "Unable to start processing job.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelJob = async (jobId: string) => {
    setError(null);
    try {
      const updated = await client.cancelProcessingJob(caseId, jobId);
      setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      setStatusMsg(`Cancellation requested for job ${jobId.slice(0, 8)}.`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CANCEL_FAILED", "Unable to cancel processing job.")
      );
    }
  };

  if (loading && !caseDetail) {
    return (
      <section className="panel">
        <p>Loading evidence processing workspace...</p>
      </section>
    );
  }

  const targetFieldChoices =
    mappingPreview && mappingPreview.classification !== "OTHER"
      ? CANONICAL_FIELDS[mappingPreview.classification]
      : [];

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
              Evidence Processing &amp; Extraction — {caseDetail?.crime_number ?? caseId}
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              Deterministic parsing, normalization, validation, and provenance tracking. Original
              evidence files are verified against SHA-256 baseline and accessed read-only.
            </p>
          </div>
          <div className="toolbar-row">
            <Link
              className="btn"
              to={`/io/cases/${caseId}/ocr`}
              style={{ textDecoration: "none" }}
            >
              Local OCR Workspace
            </Link>
            <Link className="btn" to={`/io/cases/${caseId}/evidence`} style={{ textDecoration: "none" }}>
              Back to Evidence Intake
            </Link>
          </div>
        </div>

        <h4 style={{ marginTop: "0.5rem" }}>1. Selected Files &amp; Explicit Processing Confirmation</h4>
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Process</th>
                <th>Filename</th>
                <th>Format</th>
                <th>Classification</th>
                <th>Integrity</th>
                <th>Selected</th>
                <th>Mapping</th>
              </tr>
            </thead>
            <tbody>
              {files.length === 0 ? (
                <tr>
                  <td colSpan={7}>No inventoried evidence files found for this case.</td>
                </tr>
              ) : (
                files.map((file) => {
                  const canPreviewMap =
                    file.classification !== "OTHER" &&
                    ["CSV", "XLSX", "XLS"].includes(file.detected_category);
                  return (
                    <tr key={file.id}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Queue ${file.filename}`}
                          checked={checkedIds.includes(file.id)}
                          disabled={!file.is_selected}
                          onChange={() => handleToggleFile(file.id)}
                        />
                      </td>
                      <td>
                        <div>{file.filename}</div>
                        <div className="mono" style={{ fontSize: "0.78rem", color: "#52606d" }}>
                          {file.relative_path}
                        </div>
                      </td>
                      <td>
                        {file.detected_category}
                        {file.pdf_text_capability ? (
                          <div style={{ fontSize: "0.75rem", color: "#52606d" }}>
                            {file.pdf_text_capability}
                          </div>
                        ) : null}
                      </td>
                      <td>
                        <StatusBadge tone="neutral" label={file.classification} />
                      </td>
                      <td>
                        <StatusBadge
                          tone={
                            file.integrity_status === "MATCH"
                              ? "ok"
                              : file.integrity_status === "CHANGED" ||
                                  file.integrity_status === "MISSING"
                                ? "error"
                                : "warn"
                          }
                          label={file.integrity_status}
                        />
                      </td>
                      <td>{file.is_selected ? "Yes" : "No (select on Intake page)"}</td>
                      <td>
                        {canPreviewMap ? (
                          <button
                            type="button"
                            className="btn"
                            onClick={() => void handlePreviewMapping(file)}
                          >
                            Review Mapping
                          </button>
                        ) : (
                          <span style={{ fontSize: "0.8rem", color: "#616e7c" }}>Auto / N/A</span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="notice-box" style={{ marginTop: "0.9rem" }}>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
            <input
              type="checkbox"
              checked={confirmProcessing}
              onChange={(e) => setConfirmProcessing(e.target.checked)}
            />
            <span>
              I confirm that the selected inventoried files, classifications, and column mappings
              have been reviewed and may be processed read-only with SHA-256 verification.
            </span>
          </label>
          <div style={{ marginTop: "0.6rem" }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={submitting || !confirmProcessing || checkedIds.length === 0}
              onClick={() => void handleStartProcessing()}
            >
              Start Evidence Processing ({checkedIds.length} files)
            </button>
          </div>
        </div>
      </section>

      {mappingFile && mappingPreview ? (
        <section className="panel">
          <h3 className="panel-title">
            Column Mapping Review — {mappingFile.filename} ({mappingPreview.classification})
          </h3>
          <p className="panel-subtitle">
            Detected header row #{mappingPreview.header_row_index}. Review automated suggestions and
            resolve any ambiguous columns before saving.
          </p>

          <div className="toolbar-row" style={{ marginBottom: "0.75rem" }}>
            <label htmlFor="header-row-input">Header Row Index:</label>
            <input
              id="header-row-input"
              type="number"
              min={1}
              max={50}
              value={headerRowIndex}
              onChange={(e) => setHeaderRowIndex(Number(e.target.value) || 1)}
              style={{ width: "5rem" }}
            />
            {mappingPreview.ambiguous_fields.length > 0 ? (
              <StatusBadge
                tone="warn"
                label={`Ambiguous: ${mappingPreview.ambiguous_fields.join(", ")}`}
              />
            ) : null}
          </div>

          <table className="data-table">
            <thead>
              <tr>
                <th>Canonical Target Field</th>
                <th>Confidence / Reason</th>
                <th>Source Header</th>
              </tr>
            </thead>
            <tbody>
              {targetFieldChoices.map((canonicalField) => (
                <tr key={canonicalField}>
                  <td className="mono">{canonicalField}</td>
                  <td>
                    <span style={{ fontSize: "0.82rem" }}>
                      {mappingPreview.confidence[canonicalField] ?? "UNMAPPED"} —{" "}
                      {mappingPreview.reasons[canonicalField] ?? "Not mapped automatically"}
                    </span>
                  </td>
                  <td>
                    <select
                      aria-label={`Map field ${canonicalField}`}
                      value={draftMappings[canonicalField] ?? ""}
                      onChange={(e) => {
                        const val = e.target.value;
                        setDraftMappings((prev) => {
                          const next = { ...prev };
                          if (val) {
                            next[canonicalField] = val;
                          } else {
                            delete next[canonicalField];
                          }
                          return next;
                        });
                      }}
                    >
                      <option value="">-- Unmapped --</option>
                      {mappingPreview.detected_headers.map((hdr) => (
                        <option key={hdr} value={hdr}>
                          {hdr}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="toolbar-row" style={{ marginTop: "0.75rem" }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={submitting}
              onClick={() => void handleSaveMapping()}
            >
              Save Confirmed Mapping
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                setMappingFile(null);
                setMappingPreview(null);
              }}
            >
              Close Mapping Editor
            </button>
          </div>
        </section>
      ) : null}

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.6rem" }}>
          <h3 className="panel-title" style={{ marginBottom: 0 }}>
            2. Processing Jobs &amp; Summaries
          </h3>
          <div className="toolbar-row">
            <select
              aria-label="Select processing job"
              value={selectedJobId}
              onChange={(e) => {
                setSelectedJobId(e.target.value);
                setRecordsPage(1);
              }}
            >
              <option value="">All Case Jobs</option>
              {jobs.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.id.slice(0, 8)} — {job.status} ({job.total_rows_read} rows)
                </option>
              ))}
            </select>
            <button type="button" className="btn" onClick={() => void loadWorkspace()}>
              Refresh Jobs
            </button>
          </div>
        </div>

        {activeJob ? (
          <div>
            <div className="toolbar-row" style={{ marginBottom: "0.6rem", gap: "1rem" }}>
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
              <span>
                Files: {activeJob.processed_files}/{activeJob.total_files} (failed:{" "}
                {activeJob.failed_files})
              </span>
              <span>Accepted: {activeJob.accepted_rows}</span>
              <span>Warnings: {activeJob.accepted_with_warnings_rows}</span>
              <span>Rejected: {activeJob.rejected_rows}</span>
              <span>Needs Review: {activeJob.needs_review_rows}</span>
              {activeJob.status === "QUEUED" || activeJob.status === "RUNNING" ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleCancelJob(activeJob.id)}
                >
                  Cancel Job
                </button>
              ) : null}
            </div>
            {activeJob.summary_message ? (
              <p className="panel-subtitle">{activeJob.summary_message}</p>
            ) : null}

            {activeJob.file_summaries.length > 0 ? (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>File ID</th>
                    <th>Parser</th>
                    <th>Status</th>
                    <th>Verified SHA-256</th>
                    <th>Rows</th>
                    <th>Accepted / Warn / Rej / Review</th>
                    <th>Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {activeJob.file_summaries.map((fs) => (
                    <tr key={fs.id}>
                      <td className="mono">{fs.evidence_file_id.slice(0, 8)}</td>
                      <td>
                        {fs.parser_name} v{fs.parser_version}
                      </td>
                      <td>
                        <StatusBadge
                          tone={
                            fs.status === "COMPLETED"
                              ? "ok"
                              : fs.status === "REQUIRES_OCR" || fs.status === "COMPLETED_WITH_WARNINGS"
                                ? "warn"
                                : "error"
                          }
                          label={fs.status}
                        />
                      </td>
                      <td className="mono">
                        {fs.integrity_verified_sha256
                          ? `${fs.integrity_verified_sha256.slice(0, 12)}...`
                          : "-"}
                      </td>
                      <td>{fs.rows_read}</td>
                      <td className="mono">
                        {fs.accepted_count} / {fs.warning_count} / {fs.rejected_count} /{" "}
                        {fs.needs_review_count}
                      </td>
                      <td>{fs.message ?? "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : null}
          </div>
        ) : (
          <p>No evidence processing jobs have been run for this case yet.</p>
        )}
      </section>

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <h3 className="panel-title" style={{ marginBottom: 0 }}>
            3. Extracted Records &amp; Source Traceability Review
          </h3>
          <div className="toolbar-row">
            <button
              type="button"
              className={`btn ${activeTab === "records" ? "btn-primary" : ""}`}
              onClick={() => {
                setActiveTab("records");
                setRecordsPage(1);
              }}
            >
              Parsed Records
            </button>
            <button
              type="button"
              className={`btn ${activeTab === "rejected" ? "btn-primary" : ""}`}
              onClick={() => {
                setActiveTab("rejected");
                setRecordsPage(1);
              }}
            >
              Rejected / Needs Review
            </button>
          </div>
        </div>

        {activeTab === "records" ? (
          <>
            <div className="toolbar-row" style={{ marginBottom: "0.75rem" }}>
              <label htmlFor="category-filter">Category:</label>
              <select
                id="category-filter"
                value={recordCategory}
                onChange={(e) => {
                  setRecordCategory(e.target.value as Exclude<EvidenceClassification, "OTHER">);
                  setRecordsPage(1);
                }}
              >
                <option value="CDR">CDR</option>
                <option value="IPDR">IPDR</option>
                <option value="CAF">CAF</option>
                <option value="BANK">BANK</option>
              </select>

              <label htmlFor="outcome-filter">Outcome:</label>
              <select
                id="outcome-filter"
                value={outcomeFilter}
                onChange={(e) => {
                  setOutcomeFilter(e.target.value as ValidationOutcome | "");
                  setRecordsPage(1);
                }}
              >
                <option value="">All</option>
                <option value="ACCEPTED">ACCEPTED</option>
                <option value="ACCEPTED_WITH_WARNINGS">ACCEPTED_WITH_WARNINGS</option>
                <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
              </select>
            </div>

            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Source File &amp; Ref</th>
                    <th>Outcome</th>
                    <th>Normalized Fields</th>
                    <th>Parser &amp; SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {!parsedRecords || parsedRecords.items.length === 0 ? (
                    <tr>
                      <td colSpan={4}>No parsed records match the current filters.</td>
                    </tr>
                  ) : (
                    parsedRecords.items.map((rec) => (
                      <tr key={rec.id}>
                        <td>
                          <div>{rec.source_filename}</div>
                          <div className="mono" style={{ fontSize: "0.75rem", color: "#52606d" }}>
                            {rec.source_relative_path}
                          </div>
                          <div className="mono" style={{ fontSize: "0.78rem", color: "#52606d" }}>
                            {rec.source_row_number ? `Row ${rec.source_row_number}` : ""}
                            {rec.source_page_number ? `Page ${rec.source_page_number}` : ""}
                          </div>
                        </td>
                        <td>
                          <StatusBadge
                            tone={rec.validation_outcome === "ACCEPTED" ? "ok" : "warn"}
                            label={rec.validation_outcome}
                          />
                          {rec.validation_notes ? (
                            <div style={{ fontSize: "0.78rem", marginTop: "0.2rem" }}>
                              {rec.validation_notes}
                            </div>
                          ) : null}
                        </td>
                        <td className="mono" style={{ fontSize: "0.8rem" }}>
                          {Object.entries(rec.fields)
                            .filter(([, v]) => v !== null && v !== undefined && v !== "")
                            .map(([k, v]) => `${k}: ${String(v)}`)
                            .join(" | ")}
                        </td>
                        <td className="mono" style={{ fontSize: "0.78rem" }}>
                          <div>
                            {rec.parser_name} v{rec.parser_version} (Job {rec.job_id.slice(0, 8)})
                          </div>
                          <div>{rec.source_sha256.slice(0, 12)}...</div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Source File &amp; Ref</th>
                  <th>Outcome</th>
                  <th>Rule &amp; Reason</th>
                  <th>Raw Preview</th>
                </tr>
              </thead>
              <tbody>
                {!rejectedRecords || rejectedRecords.items.length === 0 ? (
                  <tr>
                    <td colSpan={4}>No rejected records for this filter.</td>
                  </tr>
                ) : (
                  rejectedRecords.items.map((rej) => (
                    <tr key={rej.id}>
                      <td>
                        <div>{rej.source_filename}</div>
                        <div className="mono" style={{ fontSize: "0.78rem", color: "#52606d" }}>
                          {rej.source_row_number ? `Row ${rej.source_row_number}` : ""}
                          {rej.source_page_number ? `Page ${rej.source_page_number}` : ""}
                        </div>
                      </td>
                      <td>
                        <StatusBadge tone="error" label={rej.outcome} />
                      </td>
                      <td>
                        <div className="mono">{rej.validation_rule}</div>
                        <div>{rej.reason}</div>
                      </td>
                      <td className="mono" style={{ fontSize: "0.78rem" }}>
                        {JSON.stringify(rej.raw_preview)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
};
