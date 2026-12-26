import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseOcrPage } from "../features/ocr/CaseOcrPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseOcrPage UI", () => {
  it("displays capabilities, missing Tamil notice, explicit OCR confirm gate, and review versioning", async () => {
    const startOcrJob = vi.fn().mockResolvedValue({
      id: "ocr-job-1",
      case_id: "case-1",
      initiated_by_id: "u1",
      status: "COMPLETED_WITH_WARNINGS",
      ocr_engine_name: "tesseract",
      ocr_engine_version: "5.5.3",
      requested_languages: "eng",
      low_confidence_threshold: 65,
      preprocessing_options: ["grayscale"],
      total_files: 1,
      processed_files: 1,
      failed_files: 0,
      total_pages: 1,
      processed_pages: 1,
      low_confidence_pages: 1,
      failed_pages: 0,
      cancel_requested: false,
      duration_ms: 120,
      summary_message: "OCR processed 1 page(s); 1 low-confidence page(s) flagged for review.",
      created_at: "2026-02-20T00:00:00Z",
      started_at: "2026-02-20T00:00:00Z",
      completed_at: "2026-02-20T00:00:01Z",
      warnings: []
    });

    const reviewOcrPage = vi.fn().mockResolvedValue({
      id: "page-1",
      case_id: "case-1",
      job_id: "ocr-job-1",
      evidence_file_id: "ev-1",
      source_filename: "scanned_caf.pdf",
      source_relative_path: "scanned_caf.pdf",
      source_sha256: "a".repeat(64),
      page_number: 1,
      ocr_engine_name: "tesseract",
      ocr_engine_version: "5.5.3",
      language_config: "eng",
      preprocessing_applied: ["grayscale"],
      output_label: "PROCESSED EXTRACT (OCR)",
      extracted_text: "Draft OCR text",
      confidence_score: 52.0,
      is_low_confidence: true,
      processing_status: "COMPLETED",
      warning_detail: "Below threshold",
      error_detail: null,
      duration_ms: 110,
      processed_at: "2026-02-20T00:00:01Z",
      review_status: "ACCEPTED",
      reviewed_by_id: "u1",
      reviewed_at: "2026-02-20T00:01:00Z",
      review_notes: "Verified",
      latest_reviewed_text: "Corrected Text",
      reviewed_version_count: 1
    });

    const client = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-OCR-UI-1",
        incident_date: "2026-02-20",
        police_station: "Cyber PS",
        district: "Chennai",
        description: "UI test case",
        status: "OPEN",
        version: 1,
        created_by_id: "u1",
        created_by_username: "io_one",
        created_by_display_name: "Officer One",
        assigned_io_id: "u1",
        created_at: "2026-02-20T00:00:00Z",
        updated_at: "2026-02-20T00:00:00Z",
        last_activity_at: "2026-02-20T00:00:00Z",
        last_accessed_at: null,
        history: []
      }),
      getOcrCapabilities: vi.fn().mockResolvedValue({
        engine_name: "tesseract",
        engine_available: true,
        engine_version: "5.5.3",
        license_name: "Apache-2.0",
        installed_packs: ["eng", "osd"],
        languages: [
          { code: "eng", display_name: "English (eng)", available: true, missing_packs: [], detail: "Ready" },
          {
            code: "tam",
            display_name: "Tamil / தமிழ் (tam)",
            available: false,
            missing_packs: ["tam"],
            detail: "Missing language pack(s): tam."
          }
        ],
        low_confidence_threshold: 65,
        install_guidance: "Place tam.traineddata in tessdata directory."
      }),
      listOcrCandidates: vi.fn().mockResolvedValue([
        {
          evidence_file_id: "ev-1",
          filename: "scanned_caf.pdf",
          relative_path: "scanned_caf.pdf",
          detected_category: "PDF",
          classification: "CAF",
          pdf_text_capability: "LIKELY_SCANNED_OR_IMAGE",
          integrity_status: "MATCH",
          is_selected: true,
          ocr_status_hint: "NEEDS_OCR",
          reason: "PDF appears scanned.",
          supported_for_ocr: true
        }
      ]),
      listOcrJobs: vi.fn().mockResolvedValue([]),
      listOcrPages: vi.fn().mockResolvedValue({
        items: [
          {
            id: "page-1",
            case_id: "case-1",
            job_id: "ocr-job-1",
            evidence_file_id: "ev-1",
            source_filename: "scanned_caf.pdf",
            source_relative_path: "scanned_caf.pdf",
            source_sha256: "a".repeat(64),
            page_number: 1,
            ocr_engine_name: "tesseract",
            ocr_engine_version: "5.5.3",
            language_config: "eng",
            preprocessing_applied: ["grayscale"],
            output_label: "PROCESSED EXTRACT (OCR)",
            extracted_text: "Draft OCR text",
            confidence_score: 52.0,
            is_low_confidence: true,
            processing_status: "COMPLETED",
            warning_detail: "Below threshold",
            error_detail: null,
            duration_ms: 110,
            processed_at: "2026-02-20T00:00:01Z",
            review_status: "PENDING_REVIEW",
            reviewed_by_id: null,
            reviewed_at: null,
            review_notes: null,
            latest_reviewed_text: null,
            reviewed_version_count: 0
          }
        ],
        total: 1,
        page: 1,
        page_size: 25,
        total_pages: 1
      }),
      listOcrPageVersions: vi.fn().mockResolvedValue([]),
      startOcrJob,
      reviewOcrPage
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/ocr"]}>
        <Routes>
          <Route path="/io/cases/:caseId/ocr" element={<CaseOcrPage client={client} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/CR-OCR-UI-1/)).toBeInTheDocument();
      expect(screen.getByText(/Place tam\.traineddata in tessdata directory\./i)).toBeInTheDocument();
      expect(screen.getByText("PROCESSED EXTRACT (OCR)")).toBeInTheDocument();
    });

    const startBtn = screen.getByRole("button", { name: /Start Local OCR/i });
    expect(startBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox", { name: /I confirm offline OCR processing/i }));
    expect(startBtn).not.toBeDisabled();
    fireEvent.click(startBtn);

    await waitFor(() => {
      expect(startOcrJob).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByRole("button", { name: /Review \/ Edit/i }));
    await waitFor(() => {
      expect(screen.getByText(/Original OCR Text/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Reviewed \/ Corrected Text/i), {
      target: { value: "Corrected Text" }
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Corrected Version/i }));
    await waitFor(() => {
      expect(reviewOcrPage).toHaveBeenCalledWith("case-1", "page-1", {
        decision: "CORRECTED",
        reviewed_text: "Corrected Text",
        review_notes: undefined
      });
    });
  });
});
