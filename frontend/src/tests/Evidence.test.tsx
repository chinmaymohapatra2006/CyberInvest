import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseEvidencePage } from "../features/evidence/CaseEvidencePage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseEvidencePage UI", () => {
  it("renders assigned folder, inventory table, mismatch warnings, and selection controls", async () => {
    const verifyEvidenceFile = vi.fn().mockResolvedValue({
      file: {
        id: "ev-1",
        case_id: "case-1",
        folder_assignment_id: "fld-1",
        relative_path: "cdr_jan.csv",
        filename: "cdr_jan.csv",
        file_extension: ".csv",
        detected_category: "CSV",
        signature_status: "MATCH",
        pdf_text_capability: null,
        size_bytes: 120,
        file_modified_at: "2026-02-01T00:00:00Z",
        initial_scan_at: "2026-02-02T00:00:00Z",
        baseline_sha256: "a".repeat(64),
        latest_sha256: "a".repeat(64),
        integrity_status: "MATCH",
        inventory_status: "INVENTORIED",
        warning_detail: null,
        classification: "CDR",
        classification_source: "SYSTEM_SUGGESTION",
        requires_change_acknowledgement: false,
        is_selected: false
      },
      observations: []
    });
    const setEvidenceSelections = vi.fn().mockResolvedValue({
      case_id: "case-1",
      updated_count: 1,
      selected: true
    });

    const client = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-101/2026",
        incident_date: "2026-02-01",
        police_station: "Cyber PS",
        district: "Metro",
        description: "Synthetic test case",
        status: "OPEN",
        version: 1,
        created_by_id: "u1",
        created_by_username: "io_one",
        created_by_display_name: "Officer One",
        assigned_io_id: "u1",
        created_at: "2026-02-01T00:00:00Z",
        updated_at: "2026-02-01T00:00:00Z",
        last_activity_at: "2026-02-01T00:00:00Z",
        last_accessed_at: null,
        history: []
      }),
      getEvidenceFolder: vi.fn().mockResolvedValue({
        case_id: "case-1",
        active_assignment: {
          id: "fld-1",
          case_id: "case-1",
          folder_name: "evidence_dir",
          assigned_by_id: "u1",
          assigned_by_username: "io_one",
          assigned_at: "2026-02-02T00:00:00Z",
          assignment_status: "ACTIVE",
          previous_assignment_id: null,
          reassignment_reason: null,
          superseded_at: null
        },
        history: []
      }),
      listEvidenceScans: vi.fn().mockResolvedValue([
        {
          id: "scan-1",
          case_id: "case-1",
          folder_assignment_id: "fld-1",
          initiated_by_id: "u1",
          status: "COMPLETED_WITH_WARNINGS",
          total_discovered: 1,
          processed_count: 1,
          warning_count: 1,
          error_count: 0,
          total_bytes_hashed: 120,
          cancel_requested: false,
          summary_message: "1 warning",
          created_at: "2026-02-02T00:00:00Z",
          started_at: "2026-02-02T00:00:00Z",
          completed_at: "2026-02-02T00:00:01Z"
        }
      ]),
      listEvidenceFiles: vi.fn().mockResolvedValue({
        items: [
          {
            id: "ev-1",
            case_id: "case-1",
            folder_assignment_id: "fld-1",
            relative_path: "telecom/cdr_jan.csv",
            filename: "cdr_jan.csv",
            file_extension: ".csv",
            detected_category: "CSV",
            signature_status: "MATCH",
            pdf_text_capability: null,
            size_bytes: 120,
            file_modified_at: "2026-02-01T00:00:00Z",
            initial_scan_at: "2026-02-02T00:00:00Z",
            baseline_sha256: "a".repeat(64),
            latest_sha256: "a".repeat(64),
            integrity_status: "MATCH",
            inventory_status: "INVENTORIED",
            warning_detail: null,
            classification: "CDR",
            classification_source: "SYSTEM_SUGGESTION",
            requires_change_acknowledgement: false,
            is_selected: false
          }
        ],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1,
        selected_count: 0,
        changed_count: 0
      }),
      verifyEvidenceFile,
      setEvidenceSelections
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/evidence"]}>
        <Routes>
          <Route path="/io/cases/:caseId/evidence" element={<CaseEvidencePage client={client} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Evidence Intake & Integrity — CR-101\/2026/i)).toBeInTheDocument();
    });
    expect(screen.getByText("evidence_dir")).toBeInTheDocument();
    expect(screen.getByText("COMPLETED_WITH_WARNINGS")).toBeInTheDocument();
    expect(screen.getByText("cdr_jan.csv")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Verify SHA-256/i }));
    await waitFor(() => {
      expect(verifyEvidenceFile).toHaveBeenCalledWith("case-1", "ev-1");
    });

    fireEvent.click(screen.getByLabelText("Select cdr_jan.csv"));
    await waitFor(() => {
      expect(setEvidenceSelections).toHaveBeenCalledWith("case-1", ["ev-1"], true);
    });
  });
});
