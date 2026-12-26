import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseProcessingPage } from "../features/parsing/CaseProcessingPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseProcessingPage UI", () => {
  it("enforces explicit processing confirmation, saves mapping override, and displays parsed/rejected provenance", async () => {
    const startProcessingJob = vi.fn().mockResolvedValue({
      id: "job-11112222",
      case_id: "case-1",
      initiated_by_id: "u1",
      status: "COMPLETED_WITH_WARNINGS",
      total_files: 1,
      processed_files: 1,
      failed_files: 0,
      total_rows_read: 2,
      accepted_rows: 1,
      accepted_with_warnings_rows: 0,
      rejected_rows: 1,
      needs_review_rows: 0,
      cancel_requested: false,
      duration_ms: 15,
      summary_message: "Processed 1 file(s).",
      created_at: "2026-02-10T00:00:00Z",
      started_at: "2026-02-10T00:00:00Z",
      completed_at: "2026-02-10T00:00:01Z",
      file_summaries: [
        {
          id: "fs-1",
          evidence_file_id: "ev-1",
          parser_name: "csv-cdr-parser",
          parser_version: "1.0.0",
          mapping_id: "map-1",
          mapping_version: 1,
          status: "COMPLETED",
          integrity_verified_sha256: "b".repeat(64),
          rows_read: 2,
          accepted_count: 1,
          warning_count: 0,
          rejected_count: 1,
          needs_review_count: 0,
          duration_ms: 10,
          message: null
        }
      ],
      warnings: []
    });

    const saveColumnMapping = vi.fn().mockResolvedValue({
      id: "map-1",
      case_id: "case-1",
      evidence_file_id: "ev-1",
      category: "CDR",
      mapping_version: 1,
      header_row_index: 2,
      detected_headers: ["A_PARTY", "B_PARTY"],
      mappings: { calling_number: "A_PARTY", called_number: "B_PARTY" },
      ambiguous_fields: [],
      is_confirmed: true,
      confirmed_at: "2026-02-10T00:00:00Z"
    });

    const client = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-2026-99",
        incident_date: "2026-02-10",
        police_station: "Cyber PS",
        district: "Metro",
        description: "Synthetic test",
        status: "OPEN",
        version: 1,
        created_by_id: "u1",
        created_by_username: "io_one",
        created_by_display_name: "Officer One",
        assigned_io_id: "u1",
        created_at: "2026-02-10T00:00:00Z",
        updated_at: "2026-02-10T00:00:00Z",
        last_activity_at: "2026-02-10T00:00:00Z",
        last_accessed_at: null,
        history: []
      }),
      listEvidenceFiles: vi.fn().mockResolvedValue({
        items: [
          {
            id: "ev-1",
            case_id: "case-1",
            folder_assignment_id: "fld-1",
            relative_path: "cdr.csv",
            filename: "cdr.csv",
            file_extension: ".csv",
            detected_category: "CSV",
            signature_status: "MATCH",
            pdf_text_capability: null,
            size_bytes: 512,
            file_modified_at: "2026-02-10T00:00:00Z",
            initial_scan_at: "2026-02-10T00:00:00Z",
            baseline_sha256: "b".repeat(64),
            latest_sha256: "b".repeat(64),
            integrity_status: "MATCH",
            inventory_status: "INVENTORIED",
            warning_detail: null,
            classification: "CDR",
            classification_source: "IO_CONFIRMED",
            requires_change_acknowledgement: false,
            is_selected: true
          }
        ],
        total: 1,
        page: 1,
        page_size: 100,
        total_pages: 1,
        selected_count: 1,
        changed_count: 0
      }),
      listProcessingJobs: vi.fn().mockResolvedValue([]),
      previewColumnMapping: vi.fn().mockResolvedValue({
        evidence_file_id: "ev-1",
        case_id: "case-1",
        classification: "CDR",
        header_row_index: 2,
        detected_headers: ["A_PARTY", "B_PARTY"],
        suggested_mappings: { calling_number: "A_PARTY", called_number: "B_PARTY" },
        confidence: { calling_number: "HIGH", called_number: "HIGH" },
        reasons: { calling_number: "Exact match", called_number: "Exact match" },
        ambiguous_fields: [],
        saved_mapping_id: null,
        saved_mapping_version: null,
        saved_mappings: null
      }),
      saveColumnMapping,
      startProcessingJob,
      listParsedRecords: vi.fn().mockResolvedValue({
        items: [
          {
            id: "rec-1",
            case_id: "case-1",
            job_id: "job-11112222",
            evidence_file_id: "ev-1",
            category: "CDR",
            source_filename: "cdr.csv",
            source_relative_path: "cdr.csv",
            source_row_number: 3,
            source_page_number: null,
            parser_name: "csv-cdr-parser",
            parser_version: "1.0.0",
            source_sha256: "b".repeat(64),
            processed_at: "2026-02-10T00:00:01Z",
            validation_outcome: "ACCEPTED",
            validation_notes: null,
            fields: { calling_number: "9876543210", called_number: "9123456789" },
            extra_fields: {}
          }
        ],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1
      }),
      listRejectedRecords: vi.fn().mockResolvedValue({
        items: [
          {
            id: "rej-1",
            case_id: "case-1",
            job_id: "job-11112222",
            evidence_file_id: "ev-1",
            source_filename: "cdr.csv",
            source_relative_path: "cdr.csv",
            source_row_number: 4,
            source_page_number: null,
            parser_name: "csv-cdr-parser",
            parser_version: "1.0.0",
            source_sha256: "b".repeat(64),
            processed_at: "2026-02-10T00:00:01Z",
            outcome: "REJECTED",
            validation_rule: "CDR_TIMESTAMP_REQUIRED",
            reason: "Call date/timestamp is missing.",
            raw_preview: { A_PARTY: "9876543210" }
          }
        ],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1
      })
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/processing"]}>
        <Routes>
          <Route path="/io/cases/:caseId/processing" element={<CaseProcessingPage client={client} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/CR-2026-99/)).toBeInTheDocument();
    });

    const startBtn = screen.getByRole("button", { name: /Start Evidence Processing/i });
    expect(startBtn).toBeDisabled();

    // Preview and save column mapping
    fireEvent.click(screen.getByRole("button", { name: /Review Mapping/i }));
    await waitFor(() => {
      expect(screen.getByText(/Column Mapping Review/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Confirmed Mapping/i }));
    await waitFor(() => {
      expect(saveColumnMapping).toHaveBeenCalledTimes(1);
    });

    // Confirm processing explicitly
    const confirmBox = screen.getByRole("checkbox", {
      name: /I confirm that the selected inventoried files/i
    });
    fireEvent.click(confirmBox);
    expect(startBtn).not.toBeDisabled();
    fireEvent.click(startBtn);

    await waitFor(() => {
      expect(startProcessingJob).toHaveBeenCalledWith("case-1", {
        evidence_file_ids: ["ev-1"],
        confirm_processing: true,
        run_async: true
      });
    });

    // Verify parsed record provenance displays row reference
    await waitFor(() => {
      expect(screen.getByText("Row 3")).toBeInTheDocument();
    });

    // Switch to Rejected / Needs Review tab
    fireEvent.click(screen.getByRole("button", { name: /Rejected \/ Needs Review/i }));
    await waitFor(() => {
      expect(screen.getByText("CDR_TIMESTAMP_REQUIRED")).toBeInTheDocument();
    });
  });
});
