import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseDocumentsPage } from "../features/documents/CaseDocumentsPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseDocumentsPage UI", () => {
  it("lists templates, creates a preview requiring confirmation, and finalizes document", async () => {
    const createDocumentPreview = vi.fn().mockResolvedValue({
      id: "doc-1",
      case_id: "case-1",
      document_type: "REPORT",
      format: "PDF",
      language: "en",
      version_number: 1,
      parent_document_id: null,
      is_superseded: false,
      status: "PREVIEW",
      template_code: "RPT-CASE-INV_EN",
      template_version: "1.0.0",
      title: "INVESTIGATION EXTRACT & ANALYSIS REPORT — CR-DOC-1",
      output_filename: "CyberInvest_CR-DOC-1_REPORT_v1.pdf",
      file_sha256: null,
      file_size_bytes: 0,
      source_fingerprint_sha256: "f".repeat(64),
      rendered_preview: {
        sections: [
          {
            heading: "20. Mandatory Integrity & Evidence Processing Disclaimer",
            classification: "METADATA",
            paragraphs: ["This document is a processed extract. Original files are preserved unaltered."]
          }
        ]
      },
      sensitive_identifiers_confirmed: false,
      created_by_id: "u1",
      finalized_by_id: null,
      created_at: "2026-12-27T00:00:00Z",
      finalized_at: null,
      error_detail: null
    });

    const finalizeDocument = vi.fn().mockResolvedValue({
      id: "doc-1",
      case_id: "case-1",
      document_type: "REPORT",
      format: "PDF",
      language: "en",
      version_number: 1,
      parent_document_id: null,
      is_superseded: false,
      status: "FINALIZED",
      template_code: "RPT-CASE-INV_EN",
      template_version: "1.0.0",
      title: "INVESTIGATION EXTRACT & ANALYSIS REPORT — CR-DOC-1",
      output_filename: "CyberInvest_CR-DOC-1_REPORT_v1.pdf",
      file_sha256: "a".repeat(64),
      file_size_bytes: 1200,
      source_fingerprint_sha256: "f".repeat(64),
      rendered_preview: { sections: [] },
      sensitive_identifiers_confirmed: false,
      created_by_id: "u1",
      finalized_by_id: "u1",
      created_at: "2026-12-27T00:00:00Z",
      finalized_at: "2026-12-27T00:01:00Z",
      error_detail: null
    });

    const mockClient = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-DOC-1",
        incident_date: "2026-02-20",
        police_station: "Cyber PS",
        district: "Chennai",
        description: "Document test",
        status: "OPEN",
        version: 1,
        created_by_id: "u1",
        created_by_username: "io1",
        created_by_display_name: "IO One",
        assigned_io_id: "u1",
        created_at: "2026-02-20T00:00:00Z",
        updated_at: "2026-02-20T00:00:00Z",
        last_activity_at: "2026-02-20T00:00:00Z",
        last_accessed_at: null,
        history: []
      }),
      listDocumentTemplates: vi.fn().mockResolvedValue([
        {
          id: "tpl-1",
          template_code: "RPT-CASE-INV_EN",
          document_type: "REPORT",
          language: "en",
          version: "1.0.0",
          name: "Standard Cybercrime Investigation Report (English)",
          description: "Deterministic report",
          required_fields: ["investigation_scope"],
          allowed_formats: ["PDF", "DOCX"]
        }
      ]),
      listAnalysisJobs: vi.fn().mockResolvedValue([]),
      listCaseLegalReferences: vi.fn().mockResolvedValue([]),
      listCaseDocuments: vi.fn().mockResolvedValue([]),
      createDocumentPreview,
      finalizeDocument,
      regenerateDocumentVersion: vi.fn(),
      getDocumentDownloadUrl: vi.fn().mockReturnValue("/api/v1/cases/case-1/documents/doc-1/download")
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/documents"]}>
        <Routes>
          <Route
            path="/io/cases/:caseId/documents"
            element={<CaseDocumentsPage client={mockClient} />}
          />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() =>
      expect(screen.getByText(/Standard Cybercrime Investigation Report/i)).toBeInTheDocument()
    );

    fireEvent.click(screen.getByRole("button", { name: "Generate Preview" }));
    await waitFor(() =>
      expect(
        screen.getByText("This document is a processed extract. Original files are preserved unaltered.")
      ).toBeInTheDocument()
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm & Finalize" }));
    await waitFor(() => expect(finalizeDocument).toHaveBeenCalledWith("case-1", "doc-1", true));
  });
});
