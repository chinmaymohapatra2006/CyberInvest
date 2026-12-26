import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseGuidancePage } from "../features/guidance/CaseGuidancePage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseGuidancePage UI", () => {
  it("renders completeness, runs assessment, updates status cleanly, and handles unsupported queries", async () => {
    const overviewInitial = {
      completeness: {
        case_id: "case-1",
        available_categories: ["CDR"],
        missing_categories: ["CAF", "IPDR", "BANK", "SCANNED_OCR"],
        total_inventoried_files: 1,
        unprocessed_files_count: 0,
        files_needing_ocr_count: 0,
        integrity_warnings_count: 0,
        cdr_count: 5,
        ipdr_count: 0,
        caf_count: 0,
        bank_count: 0,
        rejected_records_count: 0,
        unconfirmed_mappings_count: 0,
        ocr_total_pages: 0,
        ocr_low_confidence_pages: 0,
        ocr_unreviewed_pages: 0,
        completed_analysis_jobs: 0,
        data_quality_warnings: [],
        assessment_criteria: ["Checked parsed tables."],
        limitations: "Missing categories do not imply concealment."
      },
      gaps: [
        {
          id: "gap-1",
          case_id: "case-1",
          gap_code: "GAP-001",
          rule_id: "RULE-GAP-CDR-NO-CAF",
          rule_version: "1.0.0",
          title: "CDR Records Present Without Subscriber CAF Records",
          description: "Zero CAF records parsed.",
          detection_reason: "cdr_count > 0 and caf_count == 0",
          severity: "HIGH",
          recommended_action: "Verify subscriber records.",
          limitations: "May not be acquired yet.",
          source_references: [],
          detected_at: "2026-02-22T10:00:00Z"
        }
      ],
      data_quality_issues: [],
      recommendations: [
        {
          id: "rec-1",
          case_id: "case-1",
          recommendation_key: "rec_verify_cdr_subscriber",
          rule_id: "RULE-CDR-001",
          rule_version: "1.0.0",
          title: "Verify Subscriber Information for CDR Numbers",
          description: "Subscriber information was not found in currently processed evidence.",
          triggering_observation: "cdr_count > 0 and caf_count == 0",
          reason: "Verify subscriber details before drawing conclusions.",
          source_references: [],
          suggested_steps: ["Check CAF folder."],
          priority: "HIGH",
          priority_reason: "Missing CAF data.",
          limitations: "Subscriber identity != physical operator.",
          status: "NEW",
          created_at: "2026-02-22T10:00:00Z",
          updated_at: "2026-02-22T10:00:00Z"
        }
      ]
    };

    const updateRecommendationStatus = vi.fn().mockResolvedValue({
      recommendation: { ...overviewInitial.recommendations[0], status: "ACCEPTED" },
      history: []
    });
    const askGuidanceQuestion = vi.fn().mockResolvedValue({
      supported: false,
      question_key: null,
      headline: "Unsupported Question Outside Deterministic Rules",
      answer_points: ["No answer was invented."],
      related_items: [],
      limitations: "Requires model."
    });

    const mockClient = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-GD-1",
        incident_date: "2026-02-22",
        police_station: "Cyber PS",
        district: "Chennai",
        description: "Guidance case",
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
      getGuidanceOverview: vi.fn().mockResolvedValue(overviewInitial),
      runGuidanceAssessment: vi.fn().mockResolvedValue(overviewInitial),
      updateRecommendationStatus,
      updateRecommendationPriority: vi.fn(),
      getRecommendationDetail: vi.fn(),
      reviewInconsistency: vi.fn(),
      askGuidanceQuestion
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/guidance"]}>
        <Routes>
          <Route
            path="/io/cases/:caseId/guidance"
            element={<CaseGuidancePage client={mockClient} />}
          />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() =>
      expect(
        screen.getByText("Verify Subscriber Information for CDR Numbers")
      ).toBeInTheDocument()
    );

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() =>
      expect(updateRecommendationStatus).toHaveBeenCalledWith(
        "case-1",
        "rec-1",
        "ACCEPTED",
        undefined
      )
    );

    fireEvent.change(
      screen.getByPlaceholderText(/Or enter a deterministic query/i),
      { target: { value: "Predict guilt" } }
    );
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));
    await waitFor(() =>
      expect(
        screen.getByText("Unsupported Question Outside Deterministic Rules")
      ).toBeInTheDocument()
    );
  });
});
