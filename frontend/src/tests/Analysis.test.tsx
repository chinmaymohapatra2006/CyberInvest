import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseAnalysisPage } from "../features/analysis/CaseAnalysisPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseAnalysisPage UI", () => {
  it("runs deterministic analysis, renders neutral finding category, and shows provenance", async () => {
    const runAnalysisJob = vi.fn().mockResolvedValue({
      job: {
        id: "ajob-2",
        case_id: "case-1",
        initiated_by_id: "u1",
        analysis_type: "NUMBER_PROFILE",
        algorithm_version: "1.0.0",
        status: "COMPLETED",
        parameters: { target_number: "+919876543210" },
        parameters_hash: "h".repeat(64),
        progress_pct: 100,
        total_input_records: 5,
        warnings_count: 0,
        cancel_requested: false,
        duration_ms: 12,
        summary_message: "Observed 5 CDR event(s) for +919876543210.",
        error_detail: null,
        created_at: "2026-02-22T10:05:00Z",
        started_at: "2026-02-22T10:05:00Z",
        completed_at: "2026-02-22T10:05:01Z"
      },
      findings: [
        {
          id: "f-1",
          case_id: "case-1",
          job_id: "ajob-2",
          analysis_type: "NUMBER_PROFILE",
          result_key: "number_profile_summary",
          algorithm_version: "1.0.0",
          finding_category: "CALCULATED_STATISTIC",
          title: "Deterministic Number Profile for +919876543210",
          description: "Observed 5 CDR event(s) across 2 unique contacts.",
          method_description: "Exact row-wise aggregation over CDR records.",
          parameters: { target_number: "+919876543210" },
          result_payload: {
            total_calls: 5,
            calls_by_hour: [
              { hour: 9, count: 3 },
              { hour: 14, count: 2 }
            ]
          },
          limitations: "Subscriber registration does not establish handset possession.",
          data_quality_note: null,
          source_references: [
            {
              record_id: "cdr-1",
              record_type: "CDR",
              case_id: "case-1",
              case_number: "CR-AN-1",
              evidence_file_id: "ev-1",
              source_filename: "cdr_march.csv",
              source_relative_path: "cdr_march.csv",
              row_number: 2,
              page_number: null,
              source_sha256: "a".repeat(64),
              processing_job_id: "pj-1",
              timestamp_iso: "2026-02-10T09:00:00+00:00",
              provenance_verified: true,
              unsupported_reason: null
            }
          ],
          input_record_count: 5,
          executed_by_id: "u1",
          executed_at: "2026-02-22T10:05:01Z"
        }
      ]
    });

    const mockClient = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-AN-1",
        incident_date: "2026-02-22",
        police_station: "Cyber PS",
        district: "Chennai",
        description: "Analysis test case",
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
      }),
      listAnalysisJobs: vi.fn().mockResolvedValue([]),
      getAnalysisJobDetail: vi.fn(),
      runAnalysisJob,
      runCrossCaseCorrelation: vi.fn(),
      cancelAnalysisJob: vi.fn(),
      retryAnalysisJob: vi.fn()
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/analysis"]}>
        <Routes>
          <Route
            path="/io/cases/:caseId/analysis"
            element={<CaseAnalysisPage client={mockClient} />}
          />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() =>
      expect(screen.getByText(/Deterministic Investigation Analysis/i)).toBeInTheDocument()
    );

    fireEvent.change(screen.getByPlaceholderText(/e\.g\. \+919876543210/i), {
      target: { value: "+919876543210" }
    });
    fireEvent.click(screen.getByRole("button", { name: /Execute Analysis/i }));

    await waitFor(() =>
      expect(screen.getByText("CALCULATED_STATISTIC")).toBeInTheDocument()
    );
    expect(screen.getByText(/Deterministic Number Profile for \+919876543210/i)).toBeInTheDocument();
    expect(screen.getByText(/cdr_march\.csv/i)).toBeInTheDocument();
    expect(runAnalysisJob).toHaveBeenCalledWith(
      "case-1",
      "NUMBER_PROFILE",
      expect.objectContaining({ target_number: "+919876543210" })
    );
  });
});
