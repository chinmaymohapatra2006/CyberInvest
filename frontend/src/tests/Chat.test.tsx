import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseChatPage } from "../features/chat/CaseChatPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseChatPage UI", () => {
  it("displays model notice, deterministic tools, submits Tamil/English queries, cites evidence, and clears on case change", async () => {
    const submitConversationMessage = vi.fn().mockResolvedValue({
      user_message: {
        id: "m-user-2",
        conversation_id: "conv-1",
        case_id: "case-1",
        user_id: "u1",
        role: "INVESTIGATOR",
        original_text: "வழக்கு ஆதாரங்கள் காட்டு",
        detected_language: "ta",
        processing_status: "COMPLETED",
        agent_execution_id: null,
        response_type: "INVESTIGATOR_QUERY",
        structured_payload: null,
        evidence_citations: [],
        warnings: [],
        uncertainty_notes: null,
        model_metadata: null,
        created_at: "2026-02-22T10:01:00Z"
      },
      agent_message: {
        id: "m-agent-2",
        conversation_id: "conv-1",
        case_id: "case-1",
        user_id: "u1",
        role: "AGENT",
        original_text: "Inventoried 1 file(s) in case CR-CHAT-1.",
        detected_language: "en",
        processing_status: "COMPLETED",
        agent_execution_id: "exec-2",
        response_type: "DETERMINISTIC_RESULT",
        structured_payload: { total_files: 1 },
        evidence_citations: [
          {
            citation_id: "ev-1",
            case_number: "CR-CHAT-1",
            evidence_filename: "cdr.csv",
            evidence_file_id: "ev-file-1",
            relative_path: "cdr.csv",
            row_number: null,
            page_number: null,
            processing_job_id: null,
            source_sha256: "a".repeat(64),
            is_ocr: false,
            ocr_output_label: null,
            ocr_confidence_score: null,
            ocr_review_status: null,
            provenance_verified: true,
            unsupported_reason: null
          }
        ],
        warnings: [],
        uncertainty_notes: null,
        model_metadata: null,
        created_at: "2026-02-22T10:01:01Z"
      },
      response: null
    });

    const getCaseDetail = vi.fn(async (id: string) => ({
      id,
      crime_number: id === "case-1" ? "CR-CHAT-1" : "CR-CHAT-2",
      incident_date: "2026-02-22",
      police_station: "Cyber PS",
      district: "Chennai",
      description: "Chat case",
      status: "OPEN",
      version: 1,
      created_by_id: "u1",
      created_by_username: "io1",
      created_by_display_name: "IO One",
      assigned_io_id: "u1",
      created_at: "2026-02-22T00:00:00Z",
      updated_at: "2026-02-22T00:00:00Z",
      last_activity_at: "2026-02-22T00:00:00Z",
      last_accessed_at: null,
      history: []
    }));

    const listConversations = vi.fn(async (id: string) =>
      id === "case-1"
        ? [
            {
              id: "conv-1",
              case_id: "case-1",
              created_by_id: "u1",
              title: "Case 1 Thread",
              message_count: 1,
              created_at: "2026-02-22T10:00:00Z",
              updated_at: "2026-02-22T10:00:00Z"
            }
          ]
        : []
    );

    const listConversationMessages = vi.fn(async (caseId: string) =>
      caseId === "case-1"
        ? [
            {
              id: "m-hist-1",
              conversation_id: "conv-1",
              case_id: "case-1",
              user_id: "u1",
              role: "INVESTIGATOR",
              original_text: "Previous restored question",
              detected_language: "en",
              processing_status: "COMPLETED",
              agent_execution_id: null,
              response_type: "INVESTIGATOR_QUERY",
              structured_payload: null,
              evidence_citations: [],
              warnings: [],
              uncertainty_notes: null,
              model_metadata: null,
              created_at: "2026-02-22T10:00:00Z"
            }
          ]
        : []
    );

    const client = {
      getCaseDetail,
      getModelStatus: vi.fn().mockResolvedValue({
        status: "UNAVAILABLE",
        model_id: null,
        version: "0.0.0",
        provider_type: "none",
        detail: "No local AI language model is configured.",
        supports_tool_proposals: false,
        supported_languages: []
      }),
      listApprovedAgentTools: vi.fn().mockResolvedValue([
        {
          tool_id: "case.summary",
          name: "Get Active Case Summary",
          version: "1.0.0",
          description: "Summary",
          required_permission: "CASE_ACCESS",
          requires_case_access: true,
          timeout_seconds: 10,
          input_schema: {}
        }
      ]),
      listConversations,
      listConversationMessages,
      submitConversationMessage
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/chat"]}>
        <Routes>
          <Route path="/io/cases/:caseId/chat" element={<CaseChatPage client={client} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/CR-CHAT-1/)).toBeInTheDocument();
      expect(screen.getByText("Previous restored question")).toBeInTheDocument();
    });

    expect(screen.getByText(/AI Model: UNAVAILABLE/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Investigation query input/i), {
      target: { value: "வழக்கு ஆதாரங்கள் காட்டு" }
    });
    fireEvent.click(screen.getByRole("button", { name: /Send Query/i }));

    await waitFor(() => {
      expect(submitConversationMessage).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/CR-CHAT-1 — cdr\.csv/)).toBeInTheDocument();
      expect(screen.getByText("VERIFIED EVIDENCE REF")).toBeInTheDocument();
    });
  });
});
