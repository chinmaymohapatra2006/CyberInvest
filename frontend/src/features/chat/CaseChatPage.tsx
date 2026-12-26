import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { StatusBadge } from "../../components/StatusBadge";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type {
  CaseDetail,
  ChatMessage,
  Conversation,
  ModelStatusResponse,
  RegisteredToolDescriptor
} from "../../types/api";
import { CaseStatusBadge } from "../cases/CaseStatusBadge";

export interface CaseChatPageProps {
  client: CyberInvestApiClient;
}

export const CaseChatPage: React.FC<CaseChatPageProps> = ({ client }) => {
  const { caseId = "" } = useParams();
  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [modelStatus, setModelStatus] = useState<ModelStatusResponse | null>(null);
  const [tools, setTools] = useState<RegisteredToolDescriptor[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  const [newConvTitle, setNewConvTitle] = useState("");
  const [messageInput, setMessageInput] = useState("");
  const [selectedTool, setSelectedTool] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);

  // Strict UI isolation: clear all cached case/conversation/message state on case switch.
  useEffect(() => {
    setCaseDetail(null);
    setConversations([]);
    setActiveConvId("");
    setMessages([]);
    setMessageInput("");
    setSelectedTool("");
    setError(null);
  }, [caseId]);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      const [detailRes, modelRes, toolsRes, convsRes] = await Promise.all([
        client.getCaseDetail(caseId),
        client.getModelStatus(),
        client.listApprovedAgentTools(),
        client.listConversations(caseId)
      ]);
      setCaseDetail(detailRes);
      setModelStatus(modelRes);
      setTools(toolsRes);
      setConversations(convsRes);
      if (convsRes.length > 0) {
        setActiveConvId((prev) =>
          prev && convsRes.some((c) => c.id === prev) ? prev : convsRes[0].id
        );
      } else {
        setActiveConvId("");
        setMessages([]);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CHAT_LOAD_FAILED", "Unable to load investigation chat.")
      );
    } finally {
      setLoading(false);
    }
  }, [caseId, client]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const loadMessages = useCallback(
    async (convId: string) => {
      if (!caseId || !convId) {
        setMessages([]);
        return;
      }
      try {
        const list = await client.listConversationMessages(caseId, convId);
        setMessages(list);
      } catch (err) {
        setError(
          err instanceof ApiClientError
            ? err
            : new ApiClientError("CHAT_HISTORY_FAILED", "Unable to load conversation messages.")
        );
      }
    },
    [caseId, client]
  );

  useEffect(() => {
    if (activeConvId) {
      void loadMessages(activeConvId);
    }
  }, [activeConvId, loadMessages]);

  const activeConversation = useMemo(
    () => conversations.find((c) => c.id === activeConvId) ?? null,
    [conversations, activeConvId]
  );

  const handleCreateConversation = async () => {
    if (!caseId) return;
    setError(null);
    try {
      const conv = await client.createConversation(
        caseId,
        newConvTitle.trim() || `Case Inquiry — ${caseDetail?.crime_number ?? caseId}`
      );
      setConversations((prev) => [conv, ...prev]);
      setActiveConvId(conv.id);
      setMessages([]);
      setNewConvTitle("");
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CONV_CREATE_FAILED", "Unable to create case conversation.")
      );
    }
  };

  const dispatchMessage = async (text: string, toolOverride?: string | null) => {
    if (!caseId || !text.trim()) return;
    setSending(true);
    setError(null);
    try {
      let convId = activeConvId;
      if (!convId) {
        const created = await client.createConversation(
          caseId,
          `Case Inquiry — ${caseDetail?.crime_number ?? caseId}`
        );
        setConversations((prev) => [created, ...prev]);
        setActiveConvId(created.id);
        convId = created.id;
      }
      const idemKey = `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await client.submitConversationMessage(caseId, convId, {
        message_text: text,
        requested_tool: toolOverride ?? (selectedTool || null),
        idempotency_key: idemKey
      });
      setMessages((prev) => [...prev, res.user_message, res.agent_message]);
      setMessageInput("");
      setSelectedTool("");
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CHAT_SEND_FAILED", "Unable to submit investigation query.")
      );
    } finally {
      setSending(false);
    }
  };

  const handleSubmitForm = (event: React.FormEvent) => {
    event.preventDefault();
    void dispatchMessage(messageInput);
  };

  if (loading && !caseDetail) {
    return (
      <section className="panel">
        <p>Loading case-isolated investigation chat workspace...</p>
      </section>
    );
  }

  return (
    <>
      {error ? <ErrorAlert error={error} /> : null}

      <section className="panel">
        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <div>
            <h3 className="panel-title" style={{ marginBottom: "0.2rem" }}>
              Investigation Assistant / விசாரணை உதவியாளர் —{" "}
              {caseDetail?.crime_number ?? caseId}
            </h3>
            <p className="panel-subtitle" style={{ marginBottom: 0 }}>
              Strictly isolated to this case. Deterministic investigation tools run without an AI
              model; open-ended language reasoning remains unavailable until Prompt 9+ model setup.
            </p>
          </div>
          <div className="toolbar-row">
            {caseDetail ? <CaseStatusBadge status={caseDetail.status} /> : null}
            <Link className="btn" to={`/io/cases/${caseId}`} style={{ textDecoration: "none" }}>
              Case Details
            </Link>
            <Link
              className="btn"
              to={`/io/cases/${caseId}/evidence`}
              style={{ textDecoration: "none" }}
            >
              Evidence
            </Link>
          </div>
        </div>

        {modelStatus ? (
          <div className="notice-box" style={{ marginBottom: "0.75rem" }}>
            <div className="toolbar-row" style={{ gap: "0.75rem" }}>
              <StatusBadge
                tone={modelStatus.status === "READY" ? "ok" : "warn"}
                label={`AI Model: ${modelStatus.status}`}
              />
              <span>{modelStatus.detail}</span>
            </div>
          </div>
        ) : null}

        <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.5rem" }}>
          <div className="toolbar-row">
            <label htmlFor="conv-select">
              <strong>Case Conversations:</strong>
            </label>
            <select
              id="conv-select"
              value={activeConvId}
              onChange={(e) => setActiveConvId(e.target.value)}
            >
              {conversations.length === 0 ? (
                <option value="">No saved conversation yet</option>
              ) : (
                conversations.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title} ({c.message_count} msgs)
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="toolbar-row">
            <input
              type="text"
              placeholder="New conversation title (optional)"
              aria-label="New conversation title"
              value={newConvTitle}
              onChange={(e) => setNewConvTitle(e.target.value)}
            />
            <button type="button" className="btn" onClick={() => void handleCreateConversation()}>
              New Conversation
            </button>
          </div>
        </div>
      </section>

      <section className="panel">
        <h4 style={{ marginTop: 0 }}>Deterministic Investigation Actions</h4>
        <div className="toolbar-row" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
          {tools
            .filter((t) => t.tool_id !== "evidence.metadata")
            .map((t) => (
              <button
                key={t.tool_id}
                type="button"
                className="btn"
                disabled={sending}
                onClick={() => void dispatchMessage(`Run ${t.name}`, t.tool_id)}
              >
                {t.name}
              </button>
            ))}
        </div>
      </section>

      <section className="panel">
        <h3 className="panel-title">
          Conversation History — {activeConversation?.title ?? "New Case Thread"}
        </h3>

        <div style={{ display: "grid", gap: "0.85rem", marginBottom: "1rem" }}>
          {messages.length === 0 ? (
            <p className="panel-subtitle">
              No messages in this conversation yet. Use a deterministic tool button above or enter
              an English / Tamil (தமிழ்) query below.
            </p>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                style={{
                  border: "1px solid #d9e2ec",
                  padding: "0.75rem",
                  background: msg.role === "INVESTIGATOR" ? "#f0f4f8" : "#ffffff"
                }}
              >
                <div
                  className="toolbar-row"
                  style={{ justifyContent: "space-between", marginBottom: "0.4rem" }}
                >
                  <div className="toolbar-row" style={{ gap: "0.5rem" }}>
                    <strong>{msg.role === "INVESTIGATOR" ? "Investigating Officer" : "Agent"}</strong>
                    <StatusBadge
                      tone={
                        msg.processing_status === "COMPLETED"
                          ? "ok"
                          : msg.processing_status === "MODEL_UNAVAILABLE"
                            ? "warn"
                            : "error"
                      }
                      label={msg.response_type}
                    />
                    <span className="mono" style={{ fontSize: "0.75rem", color: "#52606d" }}>
                      lang:{msg.detected_language}
                    </span>
                  </div>
                  <span className="mono" style={{ fontSize: "0.75rem", color: "#52606d" }}>
                    {msg.created_at}
                  </span>
                </div>

                <div style={{ whiteSpace: "pre-wrap", marginBottom: "0.5rem" }}>
                  {msg.original_text}
                </div>

                {msg.warnings.length > 0 ? (
                  <div style={{ fontSize: "0.82rem", color: "#8d2b0b", marginBottom: "0.4rem" }}>
                    {msg.warnings.map((w, idx) => (
                      <div key={idx}>Warning: {w}</div>
                    ))}
                  </div>
                ) : null}

                {msg.uncertainty_notes ? (
                  <div style={{ fontSize: "0.82rem", color: "#486581", marginBottom: "0.4rem" }}>
                    Note: {msg.uncertainty_notes}
                  </div>
                ) : null}

                {msg.structured_payload ? (
                  <details style={{ marginBottom: "0.45rem" }} open>
                    <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: "0.85rem" }}>
                      Deterministic Result Payload
                    </summary>
                    <pre
                      className="mono"
                      style={{
                        fontSize: "0.78rem",
                        background: "#f8fafc",
                        padding: "0.5rem",
                        overflowX: "auto"
                      }}
                    >
                      {JSON.stringify(msg.structured_payload, null, 2)}
                    </pre>
                  </details>
                ) : null}

                {msg.evidence_citations.length > 0 ? (
                  <div>
                    <strong style={{ fontSize: "0.85rem" }}>Evidence References:</strong>
                    <table className="data-table" style={{ marginTop: "0.35rem" }}>
                      <thead>
                        <tr>
                          <th>Case / File</th>
                          <th>Row / Page</th>
                          <th>SHA-256 Ref</th>
                          <th>Source Type</th>
                        </tr>
                      </thead>
                      <tbody>
                        {msg.evidence_citations.map((cit) => (
                          <tr key={cit.citation_id}>
                            <td>
                              <div>
                                {cit.case_number} — {cit.evidence_filename}
                              </div>
                              <div className="mono" style={{ fontSize: "0.72rem", color: "#52606d" }}>
                                ID: {cit.evidence_file_id}
                              </div>
                            </td>
                            <td className="mono">
                              {cit.row_number ? `Row ${cit.row_number}` : ""}
                              {cit.page_number ? `Page ${cit.page_number}` : ""}
                              {!cit.row_number && !cit.page_number ? "File Baseline" : ""}
                            </td>
                            <td className="mono" style={{ fontSize: "0.75rem" }}>
                              {cit.source_sha256 ? `${cit.source_sha256.slice(0, 14)}...` : "MISSING"}
                            </td>
                            <td>
                              {cit.is_ocr ? (
                                <StatusBadge
                                  tone="warn"
                                  label={`${cit.ocr_output_label ?? "PROCESSED EXTRACT (OCR)"} (${cit.ocr_confidence_score ?? "N/A"}% / ${cit.ocr_review_status ?? "UNREVIEWED"})`}
                                />
                              ) : cit.provenance_verified ? (
                                <StatusBadge tone="ok" label="VERIFIED EVIDENCE REF" />
                              ) : (
                                <StatusBadge
                                  tone="error"
                                  label={cit.unsupported_reason ?? "UNSUPPORTED"}
                                />
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </div>
            ))
          )}
        </div>

        <form onSubmit={handleSubmitForm} style={{ display: "grid", gap: "0.6rem" }}>
          <div className="toolbar-row">
            <label htmlFor="tool-override-select">Explicit Deterministic Tool (optional):</label>
            <select
              id="tool-override-select"
              value={selectedTool}
              onChange={(e) => setSelectedTool(e.target.value)}
            >
              <option value="">-- Automatic Deterministic Match / Query --</option>
              {tools.map((t) => (
                <option key={t.tool_id} value={t.tool_id}>
                  {t.tool_id} — {t.name}
                </option>
              ))}
            </select>
          </div>

          <textarea
            rows={3}
            aria-label="Investigation query input"
            placeholder="Type a deterministic command (e.g., 'case summary', 'list evidence', 'ocr status') or English / தமிழ் query..."
            value={messageInput}
            disabled={sending}
            onChange={(e) => setMessageInput(e.target.value)}
          />

          <div className="toolbar-row">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={sending || !messageInput.trim()}
            >
              {sending ? "Executing..." : "Send Query"}
            </button>
          </div>
        </form>
      </section>
    </>
  );
};
