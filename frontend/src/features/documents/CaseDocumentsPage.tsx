import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiClientError, type CyberInvestApiClient } from "../../services/apiClient";
import type {
  AnalysisJob,
  CaseDetail,
  CaseLegalReference,
  DocumentFormat,
  DocumentTemplate,
  DocumentType,
  GeneratedDocument
} from "../../types/api";

export interface CaseDocumentsPageProps {
  client: CyberInvestApiClient;
}

export const CaseDocumentsPage: React.FC<CaseDocumentsPageProps> = ({ client }) => {
  const { caseId = "" } = useParams<{ caseId: string }>();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [templates, setTemplates] = useState<DocumentTemplate[]>([]);
  const [analysisJobs, setAnalysisJobs] = useState<AnalysisJob[]>([]);
  const [legalRefs, setLegalRefs] = useState<CaseLegalReference[]>([]);
  const [documents, setDocuments] = useState<GeneratedDocument[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<GeneratedDocument | null>(null);

  const [docType, setDocType] = useState<DocumentType>("REPORT");
  const [templateCode, setTemplateCode] = useState("RPT-CASE-INV_EN");
  const [outputFormat, setOutputFormat] = useState<DocumentFormat>("PDF");

  const [fields, setFields] = useState<Record<string, string>>({
    investigation_scope: "Preliminary digital evidence extract & deterministic analysis summary.",
    recipient_organization: "",
    recipient_designation_or_dept: "",
    recipient_address: "",
    recipient_email: "",
    reference_number: "",
    subject: "",
    request_details: "",
    sensitive_identifier: "",
    date_range: ""
  });
  const [selectedAnalysisIds, setSelectedAnalysisIds] = useState<string[]>([]);
  const [selectedLegalIds, setSelectedLegalIds] = useState<string[]>([]);
  const [confirmSensitive, setConfirmSensitive] = useState(false);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setErrorMsg(null);
    try {
      const [detailRes, tplRes, jobsRes, legalRes, docsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.listDocumentTemplates(),
        client.listAnalysisJobs(caseId),
        client.listCaseLegalReferences(caseId),
        client.listCaseDocuments(caseId)
      ]);
      setCaseDetail(detailRes);
      setTemplates(tplRes);
      setAnalysisJobs(jobsRes);
      setLegalRefs(legalRes);
      setDocuments(docsRes);
      if (docsRes.length > 0 && !selectedDoc) {
        setSelectedDoc(docsRes[0]);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load documents UI.");
    }
  }, [caseId, client, selectedDoc]);

  useEffect(() => {
    void loadWorkspace();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId]);

  const matchingTemplates = templates.filter((t) => t.document_type === docType);
  const activeTemplate =
    matchingTemplates.find((t) => t.template_code === templateCode) ?? matchingTemplates[0];

  const handleDocTypeChange = (nextType: DocumentType) => {
    setDocType(nextType);
    const first = templates.find((t) => t.document_type === nextType);
    if (first) {
      setTemplateCode(first.template_code);
      setOutputFormat(first.allowed_formats[0] ?? "PDF");
    }
  };

  const handleCreatePreview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!caseId || !activeTemplate) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const prev = await client.createDocumentPreview(caseId, {
        document_type: docType,
        output_format: outputFormat,
        template_code: activeTemplate.template_code,
        fields,
        selected_analysis_job_ids: selectedAnalysisIds,
        selected_legal_reference_ids: selectedLegalIds,
        sensitive_identifiers_confirmed: confirmSensitive
      });
      setSelectedDoc(prev);
      setDocuments(await client.listCaseDocuments(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Preview generation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFinalize = async (docId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const finalized = await client.finalizeDocument(caseId, docId, true);
      setSelectedDoc(finalized);
      setDocuments(await client.listCaseDocuments(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Finalization failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegenerate = async (docId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const regen = await client.regenerateDocumentVersion(caseId, docId);
      setSelectedDoc(regen);
      setDocuments(await client.listCaseDocuments(caseId));
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Regeneration failed.");
    } finally {
      setBusy(false);
    }
  };

  const previewSections =
    (selectedDoc?.rendered_preview?.sections as
      | Array<{ heading: string; classification: string; paragraphs: string[] }>
      | undefined) ?? [];

  return (
    <section className="stack">
      <div className="card">
        <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2 style={{ margin: 0 }}>
              Investigation Reports, Official Letters & Email Drafts —{" "}
              {caseDetail?.crime_number ?? caseId}
            </h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Controlled template generation with human preview confirmation, immutable versions,
              and SHA-256 verification. Email drafts never send mail automatically.
            </p>
          </div>
          <div className="toolbar-row">
            <Link className="btn" to={`/io/cases/${caseId}`} style={{ textDecoration: "none" }}>
              Case Overview
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/legal`}
              style={{ textDecoration: "none" }}
            >
              Legal References
            </Link>
          </div>
        </div>

        {errorMsg && (
          <div className="error-banner" role="alert" style={{ marginTop: "10px" }}>
            {errorMsg}
          </div>
        )}
      </div>

      <form className="card" onSubmit={(e) => void handleCreatePreview(e)}>
        <h3 style={{ marginTop: 0 }}>1. Configure Controlled Preview</h3>
        <div className="form-grid" style={{ gap: "10px" }}>
          <div className="toolbar-row" style={{ gap: "12px", flexWrap: "wrap" }}>
            <label style={{ flex: 1 }}>
              <span>Document Type</span>
              <select
                aria-label="Document Type"
                value={docType}
                onChange={(e) => handleDocTypeChange(e.target.value as DocumentType)}
              >
                <option value="REPORT">Investigation Report</option>
                <option value="OFFICIAL_LETTER">Official Letter (Telecom / Bank / Authority)</option>
                <option value="EMAIL_DRAFT">Email Draft (Plain-Text Offline Only)</option>
              </select>
            </label>

            <label style={{ flex: 1 }}>
              <span>Controlled Template</span>
              <select
                aria-label="Controlled Template"
                value={activeTemplate?.template_code ?? templateCode}
                onChange={(e) => setTemplateCode(e.target.value)}
              >
                {matchingTemplates.map((t) => (
                  <option key={t.id} value={t.template_code}>
                    {t.name} (v{t.version})
                  </option>
                ))}
              </select>
            </label>

            <label style={{ flex: 1 }}>
              <span>Output Format</span>
              <select
                aria-label="Output Format"
                value={outputFormat}
                onChange={(e) => setOutputFormat(e.target.value as DocumentFormat)}
              >
                {(activeTemplate?.allowed_formats ?? ["PDF", "DOCX"]).map((fmt) => (
                  <option key={fmt} value={fmt}>
                    {fmt}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {docType === "REPORT" && (
            <label>
              <span>Investigation Scope / Objective (required)</span>
              <input
                type="text"
                value={fields.investigation_scope}
                onChange={(e) =>
                  setFields((prev) => ({ ...prev, investigation_scope: e.target.value }))
                }
              />
            </label>
          )}

          {docType !== "REPORT" && (
            <>
              {docType === "OFFICIAL_LETTER" && (
                <div className="toolbar-row" style={{ gap: "10px" }}>
                  <label style={{ flex: 1 }}>
                    <span>Recipient Organization (required)</span>
                    <input
                      type="text"
                      value={fields.recipient_organization}
                      onChange={(e) =>
                        setFields((prev) => ({ ...prev, recipient_organization: e.target.value }))
                      }
                      placeholder="e.g. Nodal Officer, State Bank"
                    />
                  </label>
                  <label style={{ flex: 1 }}>
                    <span>Designation / Dept (required)</span>
                    <input
                      type="text"
                      value={fields.recipient_designation_or_dept}
                      onChange={(e) =>
                        setFields((prev) => ({
                          ...prev,
                          recipient_designation_or_dept: e.target.value
                        }))
                      }
                    />
                  </label>
                  <label style={{ flex: 1 }}>
                    <span>Reference Number (required)</span>
                    <input
                      type="text"
                      value={fields.reference_number}
                      onChange={(e) =>
                        setFields((prev) => ({ ...prev, reference_number: e.target.value }))
                      }
                    />
                  </label>
                </div>
              )}

              {docType === "EMAIL_DRAFT" && (
                <label>
                  <span>Recipient Email Address (required — never invented)</span>
                  <input
                    type="email"
                    value={fields.recipient_email}
                    onChange={(e) =>
                      setFields((prev) => ({ ...prev, recipient_email: e.target.value }))
                    }
                    placeholder="nodal@institution.example"
                  />
                </label>
              )}

              <label>
                <span>Subject (required)</span>
                <input
                  type="text"
                  value={fields.subject}
                  onChange={(e) => setFields((prev) => ({ ...prev, subject: e.target.value }))}
                />
              </label>

              <label>
                <span>Request Details (required)</span>
                <textarea
                  rows={2}
                  value={fields.request_details}
                  onChange={(e) =>
                    setFields((prev) => ({ ...prev, request_details: e.target.value }))
                  }
                />
              </label>

              <label>
                <span>Authorized Sensitive Identifier (Phone / Account / UTR — optional)</span>
                <input
                  type="text"
                  value={fields.sensitive_identifier}
                  onChange={(e) =>
                    setFields((prev) => ({ ...prev, sensitive_identifier: e.target.value }))
                  }
                />
              </label>

              <label style={{ flexDirection: "row", alignItems: "center", gap: "8px" }}>
                <input
                  type="checkbox"
                  checked={confirmSensitive}
                  onChange={(e) => setConfirmSensitive(e.target.checked)}
                />
                <span>Confirm authorization to include confidential details/identifiers</span>
              </label>
            </>
          )}

          {analysisJobs.length > 0 && (
            <div>
              <strong>Include Deterministic Analysis Outputs:</strong>
              <div className="toolbar-row" style={{ flexWrap: "wrap", gap: "8px" }}>
                {analysisJobs.map((j) => (
                  <label key={j.id} style={{ flexDirection: "row", gap: "4px" }}>
                    <input
                      type="checkbox"
                      checked={selectedAnalysisIds.includes(j.id)}
                      onChange={(e) =>
                        setSelectedAnalysisIds((prev) =>
                          e.target.checked ? [...prev, j.id] : prev.filter((id) => id !== j.id)
                        )
                      }
                    />
                    <span>
                      {j.analysis_type} ({j.status})
                    </span>
                  </label>
                ))}
              </div>
            </div>
          )}

          {legalRefs.length > 0 && (
            <div>
              <strong>Include Verified Case Legal References:</strong>
              <div className="toolbar-row" style={{ flexWrap: "wrap", gap: "8px" }}>
                {legalRefs.map((lr) => (
                  <label key={lr.id} style={{ flexDirection: "row", gap: "4px" }}>
                    <input
                      type="checkbox"
                      checked={selectedLegalIds.includes(lr.id)}
                      onChange={(e) =>
                        setSelectedLegalIds((prev) =>
                          e.target.checked ? [...prev, lr.id] : prev.filter((id) => id !== lr.id)
                        )
                      }
                    />
                    <span>{String((lr.advisory as Record<string, unknown>).relevant_provision ?? lr.id)}</span>
                  </label>
                ))}
              </div>
            </div>
          )}
        </div>

        <button type="submit" className="btn-primary" disabled={busy} style={{ marginTop: "12px" }}>
          {busy ? "Generating Preview..." : "Generate Preview"}
        </button>
      </form>

      {selectedDoc && (
        <div className="card">
          <div className="toolbar-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <h3 style={{ margin: 0 }}>{selectedDoc.title}</h3>
              <small className="muted">
                Status: <strong>{selectedDoc.status}</strong> | Version v{selectedDoc.version_number}{" "}
                {selectedDoc.is_superseded ? "[SUPERSEDED]" : ""} | Format: {selectedDoc.format}
                {selectedDoc.file_sha256 ? ` | SHA-256: ${selectedDoc.file_sha256.slice(0, 16)}...` : ""}
              </small>
            </div>
            <div className="toolbar-row">
              {selectedDoc.status === "PREVIEW" && (
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => void handleFinalize(selectedDoc.id)}
                >
                  Confirm & Finalize
                </button>
              )}
              {selectedDoc.status === "FINALIZED" && (
                <>
                  <a
                    className="btn-primary"
                    href={client.getDocumentDownloadUrl(caseId, selectedDoc.id)}
                    download={selectedDoc.output_filename}
                    style={{ textDecoration: "none" }}
                  >
                    Download {selectedDoc.format}
                  </a>
                  <button
                    type="button"
                    className="btn"
                    disabled={busy}
                    onClick={() => void handleRegenerate(selectedDoc.id)}
                  >
                    Regenerate New Version
                  </button>
                </>
              )}
            </div>
          </div>

          <div className="stack" style={{ marginTop: "10px" }}>
            {previewSections.map((sec, idx) => (
              <div
                key={idx}
                style={{ border: "1px solid #e2e8f0", borderRadius: "6px", padding: "8px" }}
              >
                <strong>{sec.heading}</strong>{" "}
                <span className="muted" style={{ fontSize: "0.78rem" }}>
                  [{sec.classification}]
                </span>
                {sec.paragraphs.map((p, pi) => (
                  <p key={pi} style={{ margin: "3px 0", fontSize: "0.88rem" }}>
                    {p}
                  </p>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Document Versions & History ({documents.length})</h3>
        {documents.length === 0 ? (
          <p className="muted">No previews or finalized documents exist for this case yet.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Title & Version</th>
                <th>Type / Format</th>
                <th>Status</th>
                <th>SHA-256</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id}>
                  <td>
                    <strong>{d.output_filename}</strong> (v{d.version_number}
                    {d.is_superseded ? " — Superseded" : ""})
                  </td>
                  <td>
                    {d.document_type} / {d.format} ({d.language})
                  </td>
                  <td>{d.status}</td>
                  <td>
                    <code>{d.file_sha256 ? `${d.file_sha256.slice(0, 12)}...` : "Pending"}</code>
                  </td>
                  <td>
                    <button type="button" className="btn" onClick={() => setSelectedDoc(d)}>
                      Open
                    </button>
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
