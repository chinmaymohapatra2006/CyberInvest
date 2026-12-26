import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseLegalPage } from "../features/legal/CaseLegalPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("CaseLegalPage UI", () => {
  it("renders mandatory legal disclaimer, offline search hits, and case-linked advisory", async () => {
    const requestCaseLegalAdvisory = vi.fn().mockResolvedValue([]);
    const listCaseLegalReferences = vi.fn().mockResolvedValue([
      {
        id: "ref-1",
        case_id: "case-1",
        provision_id: "prov-1",
        provision_version_id: "ver-1",
        requires_legal_cell_review: true,
        marked_for_review: false,
        review_notes: null,
        created_at: "2026-12-27T00:00:00Z",
        advisory: {
          relevant_provision: "IT Act 2000 Section 66D",
          text_label: "SYSTEM_CURATED_OFFICIAL_SUMMARY_NOT_VERBATIM",
          text_or_summary: "Penalizes cheating by personation using computer resource.",
          relevance_basis: "Scenario mentions online phishing.",
          legal_cell_warning: "Refer this assessment to the competent Legal Cell."
        }
      }
    ]);

    const mockClient = {
      getCaseDetail: vi.fn().mockResolvedValue({
        id: "case-1",
        crime_number: "CR-LG-1",
        incident_date: "2026-02-15",
        police_station: "Cyber PS",
        district: "Chennai",
        description: "Legal test",
        status: "OPEN",
        version: 1,
        created_by_id: "u1",
        created_by_username: "io1",
        created_by_display_name: "IO One",
        assigned_io_id: "u1",
        created_at: "2026-02-15T00:00:00Z",
        updated_at: "2026-02-15T00:00:00Z",
        last_activity_at: "2026-02-15T00:00:00Z",
        last_accessed_at: null,
        history: []
      }),
      listLegalPackageStatus: vi.fn().mockResolvedValue([
        {
          id: "pkg-1",
          package_version: "legal-in-cyber-v1.0.0",
          title: "India Cybercrime Baseline",
          created_at_package: "2026-12-27T00:00:00Z",
          source_verified_at: "2026-12-27T00:00:00Z",
          installed_at: "2026-12-27T00:00:00Z",
          manifest_sha256: "a".repeat(64),
          signature_status: "SHA256_SEAL_VERIFIED",
          status: "ACTIVE",
          is_outdated: false,
          provisions_count: 16
        }
      ]),
      searchLegalProvisions: vi.fn().mockResolvedValue([
        {
          provision_id: "prov-1",
          version_id: "ver-1",
          act_code: "IT_ACT",
          act_name: "Information Technology Act, 2000",
          short_name: "IT Act 2000",
          section_number: "66D",
          heading: "Punishment for cheating by personation by using computer resource",
          topic_tags: ["phishing"],
          statutory_text: null,
          is_verbatim_text: false,
          summary_text: "Covers online impersonation.",
          version_identifier: "ITACT-2008-AMENDED",
          effective_from: "2009-10-27",
          effective_to: null,
          repealed_or_superseded: false,
          amendment_note: null,
          verification_status: "VERIFIED_OFFICIAL_SUMMARY",
          verified_at: "2026-12-27T00:00:00Z",
          official_source_name: "MeitY",
          official_source_url: "https://www.indiacode.nic.in/handle/123456789/1999",
          package_status: "ACTIVE"
        }
      ]),
      getLegalProvisionDetail: vi.fn(),
      requestCaseLegalAdvisory,
      listCaseLegalReferences,
      markCaseLegalReview: vi.fn()
    } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-1/legal"]}>
        <Routes>
          <Route path="/io/cases/:caseId/legal" element={<CaseLegalPage client={mockClient} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() =>
      expect(screen.getByText(/verify applicable provisions, amendments/i)).toBeInTheDocument()
    );
    expect(screen.getByText(/IT Act 2000 Sec 66D/i)).toBeInTheDocument();

    fireEvent.change(
      screen.getByPlaceholderText(/Relevant provisions for phishing impersonation/i),
      { target: { value: "Check Section 66D applicability" } }
    );
    fireEvent.click(screen.getByRole("button", { name: /Retrieve Case Legal References/i }));

    await waitFor(() =>
      expect(requestCaseLegalAdvisory).toHaveBeenCalledWith(
        "case-1",
        expect.objectContaining({ question_asked: "Check Section 66D applicability" })
      )
    );
  });
});
