import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  EvidenceCategory,
  EvidenceClassification,
  EvidenceListResponse,
  FolderStateResponse,
  IntegrityStatus,
  ScanTask
} from "../../types/api";

export interface CaseEvidencePageProps {
  client: CyberInvestApiClient;
}

export const CaseEvidencePage: React.FC<CaseEvidencePageProps> = ({ client }) => {
  const { caseId = "" } = useParams();
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [folderState, setFolderState] = useState<FolderStateResponse | null>(null);
  const [scans, setScans] = useState<ScanTask[]>([]);
  const [inventory, setInventory] = useState<EvidenceListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [folderPathInput, setFolderPathInput] = useState("");
  const [confirmAssign, setConfirmAssign] = useState(false);
  const [reassignReason, setReassignReason] = useState("");

  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<EvidenceCategory | "">("");
  const [classification, setClassification] = useState<EvidenceClassification | "">("");
  const [integrityStatus, setIntegrityStatus] = useState<IntegrityStatus | "">("");
  const [page, setPage] = useState(1);

  const [ackTargetId, setAckTargetId] = useState<string | null>(null);
  const [ackReason, setAckReason] = useState("");

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [cDetail, fState, scanList, filesResp] = await Promise.all([
        client.getCaseDetail(caseId),
        client.getEvidenceFolder(caseId),
        client.listEvidenceScans(caseId),
        client.listEvidenceFiles(caseId, {
          search: search.trim() || undefined,
          category: category || undefined,
          classification: classification || undefined,
          integrity_status: integrityStatus || undefined,
          page,
          page_size: 20
        })
      ]);
      setCaseDetail(cDetail);
      setFolderState(fState);
      setScans(scanList);
      setInventory(filesResp);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("EVIDENCE_LOAD_FAILED", "Unable to load case evidence.")
      );
    } finally {
      setLoading(false);
    }
  }, [caseId, client, search, category, classification, integrityStatus, page]);

  useEffect(() => {
    setCaseDetail(null);
    setFolderState(null);
    setScans([]);
    setInventory(null);
    setLoading(true);
    void loadAll();
  }, [caseId, loadAll]);

  const latestScan = scans[0] ?? null;
  const activeScan = scans.find((s) => s.status === "QUEUED" || s.status === "RUNNING") ?? null;

  useEffect(() => {
    if (!activeScan) {
      return;
    }
    const timer = globalThis.setInterval(() => {
      void loadAll();
    }, 1500);
    return () => globalThis.clearInterval(timer);
  }, [activeScan, loadAll]);

  const handleAssignFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      const isReassign = Boolean(folderState?.active_assignment);
      if (isReassign) {
        await client.reassignEvidenceFolder(
          caseId,
          folderPathInput,
          confirmAssign,
          reassignReason
        );
        setStatusMsg("Evidence folder reassigned; prior assignment history preserved.");
      } else {
        await client.assignEvidenceFolder(caseId, folderPathInput, confirmAssign);
        setStatusMsg("Evidence folder assigned in read-only intake mode.");
      }
      setFolderPathInput("");
      setConfirmAssign(false);
      setReassignReason("");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("FOLDER_ASSIGN_FAILED", "Failed to assign folder.")
      );
    }
  };

  const handleStartScan = async () => {
    setError(null);
    setStatusMsg(null);
    try {
      await client.startEvidenceScan(caseId, true);
      setStatusMsg("Inventory scan initiated.");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("SCAN_START_FAILED", "Failed to start inventory scan.")
      );
    }
  };

  const handleCancelScan = async (scanId: string) => {
    setError(null);
    try {
      await client.cancelEvidenceScan(caseId, scanId);
      setStatusMsg("Cancellation requested for active scan.");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("SCAN_CANCEL_FAILED", "Failed to cancel scan.")
      );
    }
  };

  const handleVerifyFile = async (fileId: string) => {
    setError(null);
    setStatusMsg(null);
    try {
      const res = await client.verifyEvidenceFile(caseId, fileId);
      setStatusMsg(
        `SHA-256 verification for '${res.file.filename}': ${res.file.integrity_status}.`
      );
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("VERIFY_FAILED", "Hash reverification failed.")
      );
    }
  };

  const handleClassificationChange = async (
    fileId: string,
    nextClass: EvidenceClassification
  ) => {
    setError(null);
    try {
      await client.updateEvidenceClassification(caseId, fileId, nextClass, "CORRECT");
      setStatusMsg("Evidence classification updated.");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CLASS_FAILED", "Classification update failed.")
      );
    }
  };

  const handleSelectionToggle = async (fileId: string, nextSelected: boolean) => {
    setError(null);
    try {
      await client.setEvidenceSelections(caseId, [fileId], nextSelected);
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("SELECTION_FAILED", "File selection update failed.")
      );
    }
  };

  const handleAcknowledgeChange = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!ackTargetId) return;
    setError(null);
    try {
      await client.acknowledgeEvidenceChange(caseId, ackTargetId, ackReason);
      setAckTargetId(null);
      setAckReason("");
      setStatusMsg("Detected file change explicitly acknowledged.");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("ACK_FAILED", "Change acknowledgement failed.")
      );
    }
  };

  if (loading && !caseDetail) {
    return (
      <section className="panel">
        <p>Loading case evidence workspace...</p>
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
              Evidence Intake &amp; Integrity — {caseDetail?.crime_number ?? caseId}
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              Read-only local folder intake, SHA-256 baseline tracking, file selection, and
              explicit evidence processing handoff.
            </p>
          </div>
          <div className="toolbar-row">
            <Link
              className="btn btn-primary"
              to={`/io/cases/${caseId}/processing`}
              style={{ textDecoration: "none" }}
            >
              Process Selected Evidence
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/ocr`}
              style={{ textDecoration: "none" }}
            >
              Local OCR (Scanned PDFs / Images)
            </Link>
            <Link className="btn" to={`/io/cases/${caseId}`} style={{ textDecoration: "none" }}>
              Back to Case
            </Link>
          </div>
        </div>

        <table className="data-table">
          <tbody>
            <tr>
              <th>Assigned Folder</th>
              <td className="mono">
                {folderState?.active_assignment
                  ? folderState.active_assignment.folder_name
                  : "Not Assigned"}
              </td>
              <th>Latest Scan Status</th>
              <td>
                {latestScan ? (
                  <StatusBadge
                    tone={
                      latestScan.status === "COMPLETED"
                        ? "ok"
                        : latestScan.status === "FAILED" || latestScan.status === "CANCELLED"
                          ? "error"
                          : "warn"
                    }
                    label={latestScan.status}
                  />
                ) : (
                  <StatusBadge tone="neutral" label="NO SCANS RUN" />
                )}
              </td>
            </tr>
            <tr>
              <th>Last Scan Time</th>
              <td className="mono">{latestScan?.completed_at ?? latestScan?.started_at ?? "-"}</td>
              <th>Files Selected / Changed</th>
              <td className="mono">
                {inventory ? `${inventory.selected_count} selected / ${inventory.changed_count} flagged` : "-"}
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h3 className="panel-title">
          {folderState?.active_assignment
            ? "Reassign Evidence Folder (Explicit Confirmation Required)"
            : "Assign Existing Evidence Folder"}
        </h3>
        {folderState?.active_assignment ? (
          <div className="notice-box" style={{ marginBottom: "0.75rem" }}>
            <strong>Current Active Folder: {folderState.active_assignment.folder_name}</strong>
            <span>
              Assigned by {folderState.active_assignment.assigned_by_username} on{" "}
              {folderState.active_assignment.assigned_at}. Reassigning marks this assignment
              SUPERSEDED while preserving prior records. CyberInvest AI never creates or moves folders.
            </span>
          </div>
        ) : null}

        <form className="form-stack" onSubmit={(e) => void handleAssignFolder(e)}>
          <label className="form-field">
            Existing Local Folder Path
            <input
              type="text"
              className="input-control"
              placeholder="e.g. D:\Cases\CR-104-2026\Evidence"
              value={folderPathInput}
              onChange={(e) => setFolderPathInput(e.target.value)}
              required
            />
          </label>
          {folderState?.active_assignment ? (
            <label className="form-field">
              Reassignment Reason (mandatory, min 10 characters)
              <input
                type="text"
                className="input-control"
                value={reassignReason}
                onChange={(e) => setReassignReason(e.target.value)}
                required
              />
            </label>
          ) : null}
          <label className="toolbar-row" style={{ fontSize: "0.88rem" }}>
            <input
              type="checkbox"
              checked={confirmAssign}
              onChange={(e) => setConfirmAssign(e.target.checked)}
            />
            <span>
              I confirm this existing local folder belongs to this case and will be accessed read-only.
            </span>
          </label>
          <div className="toolbar-row">
            <button type="submit" className="btn-primary">
              {folderState?.active_assignment ? "Confirm Reassignment" : "Assign Folder"}
            </button>
            {folderState?.active_assignment ? (
              <button
                type="button"
                className="btn"
                disabled={Boolean(activeScan)}
                onClick={() => void handleStartScan()}
              >
                {activeScan ? "Scan In Progress..." : "Start Inventory Scan"}
              </button>
            ) : null}
            {activeScan ? (
              <button
                type="button"
                className="btn-danger"
                onClick={() => void handleCancelScan(activeScan.id)}
              >
                Cancel Active Scan
              </button>
            ) : null}
          </div>
        </form>
      </section>

      {ackTargetId ? (
        <section className="panel">
          <h3 className="panel-title">Acknowledge Detected File Change</h3>
          <form className="form-stack" onSubmit={(e) => void handleAcknowledgeChange(e)}>
            <label className="form-field">
              Authorization Reason (min 10 characters)
              <input
                type="text"
                className="input-control"
                value={ackReason}
                onChange={(e) => setAckReason(e.target.value)}
                required
              />
            </label>
            <div className="toolbar-row">
              <button type="submit" className="btn-primary">
                Confirm Acknowledgement
              </button>
              <button type="button" className="btn" onClick={() => setAckTargetId(null)}>
                Cancel
              </button>
            </div>
          </form>
        </section>
      ) : null}

      <section className="panel">
        <h3 className="panel-title">Evidence Inventory</h3>
        <div className="grid-two" style={{ marginBottom: "1rem" }}>
          <input
            type="search"
            className="input-control"
            placeholder="Search filename or relative path..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <div className="toolbar-row">
            <select
              className="input-control"
              value={category}
              onChange={(e) => {
                setCategory(e.target.value as EvidenceCategory | "");
                setPage(1);
              }}
              aria-label="Filter by file type"
            >
              <option value="">All File Types</option>
              <option value="CSV">CSV</option>
              <option value="XLSX">XLSX</option>
              <option value="XLS">XLS</option>
              <option value="PDF">PDF</option>
              <option value="IMAGE">IMAGE</option>
              <option value="TEXT">TEXT</option>
              <option value="UNSUPPORTED">UNSUPPORTED</option>
            </select>
            <select
              className="input-control"
              value={classification}
              onChange={(e) => {
                setClassification(e.target.value as EvidenceClassification | "");
                setPage(1);
              }}
              aria-label="Filter by classification"
            >
              <option value="">All Classifications</option>
              <option value="CDR">CDR</option>
              <option value="IPDR">IPDR</option>
              <option value="CAF">CAF</option>
              <option value="BANK">BANK</option>
              <option value="OTHER">OTHER</option>
            </select>
            <select
              className="input-control"
              value={integrityStatus}
              onChange={(e) => {
                setIntegrityStatus(e.target.value as IntegrityStatus | "");
                setPage(1);
              }}
              aria-label="Filter by integrity status"
            >
              <option value="">All Integrity States</option>
              <option value="MATCH">MATCH (Verified)</option>
              <option value="CHANGED">CHANGED (Mismatch)</option>
              <option value="MISSING">MISSING</option>
              <option value="UNREADABLE">UNREADABLE</option>
            </select>
          </div>
        </div>

        <table className="data-table">
          <thead>
            <tr>
              <th>Select</th>
              <th>File</th>
              <th>Type</th>
              <th>Size</th>
              <th>Classification</th>
              <th>SHA-256 Status</th>
              <th>Warnings</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {!inventory || inventory.items.length === 0 ? (
              <tr>
                <td colSpan={8}>No inventoried evidence files found.</td>
              </tr>
            ) : (
              inventory.items.map((f) => (
                <tr key={f.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select ${f.filename}`}
                      checked={f.is_selected}
                      onChange={(e) => void handleSelectionToggle(f.id, e.target.checked)}
                    />
                  </td>
                  <td>
                    <div className="mono">{f.filename}</div>
                    <div style={{ fontSize: "0.78rem", color: "#475569" }}>{f.relative_path}</div>
                  </td>
                  <td className="mono">
                    {f.detected_category}
                    {f.signature_status === "MISMATCH" ? " (SIG MISMATCH)" : ""}
                  </td>
                  <td className="mono">{f.size_bytes} B</td>
                  <td>
                    <select
                      className="input-control"
                      aria-label={`Classification for ${f.filename}`}
                      value={f.classification}
                      onChange={(e) =>
                        void handleClassificationChange(
                          f.id,
                          e.target.value as EvidenceClassification
                        )
                      }
                    >
                      <option value="CDR">CDR</option>
                      <option value="IPDR">IPDR</option>
                      <option value="CAF">CAF</option>
                      <option value="BANK">BANK</option>
                      <option value="OTHER">OTHER</option>
                    </select>
                  </td>
                  <td>
                    <StatusBadge
                      tone={
                        f.integrity_status === "MATCH"
                          ? "ok"
                          : f.integrity_status === "CHANGED" || f.integrity_status === "MISSING"
                            ? "error"
                            : "warn"
                      }
                      label={f.integrity_status}
                    />
                  </td>
                  <td style={{ fontSize: "0.82rem" }}>{f.warning_detail ?? "-"}</td>
                  <td>
                    <div className="toolbar-row">
                      <button
                        type="button"
                        className="btn"
                        onClick={() => void handleVerifyFile(f.id)}
                      >
                        Verify SHA-256
                      </button>
                      {f.requires_change_acknowledgement ? (
                        <button
                          type="button"
                          className="btn-danger"
                          onClick={() => setAckTargetId(f.id)}
                        >
                          Acknowledge
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>

        {inventory ? (
          <div className="toolbar-row" style={{ marginTop: "0.85rem", justifyContent: "space-between" }}>
            <span className="mono">
              Total: {inventory.total} | Page {inventory.page} of {inventory.total_pages}
            </span>
            <div className="toolbar-row">
              <button
                type="button"
                className="btn"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn"
                disabled={page >= inventory.total_pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        ) : null}
      </section>
    </>
  );
};
