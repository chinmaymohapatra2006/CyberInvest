import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CaseCreatePage } from "../features/cases/CaseCreatePage";
import { CaseDetailPage } from "../features/cases/CaseDetailPage";
import { CaseListPage } from "../features/cases/CaseListPage";
import type { CyberInvestApiClient } from "../services/apiClient";

describe("IO Case Management UI", () => {
  it("submits CaseCreatePage with idempotency_key and navigates on success", async () => {
    const createCase = vi.fn().mockResolvedValue({
      id: "case-1",
      crime_number: "CR-101/2026",
      incident_date: "2026-02-01",
      police_station: "Cyber PS",
      district: "Metro",
      description: "Synthetic fraud description over ten chars.",
      status: "OPEN",
      version: 1,
      created_by_id: "u1",
      created_by_username: "io_one",
      created_by_display_name: "Officer One",
      assigned_io_id: "u1",
      created_at: "2026-02-02T00:00:00Z",
      updated_at: "2026-02-02T00:00:00Z",
      last_activity_at: "2026-02-02T00:00:00Z",
      last_accessed_at: "2026-02-02T00:00:00Z",
      history: []
    });
    const client = { createCase } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/new"]}>
        <Routes>
          <Route path="/io/cases/new" element={<CaseCreatePage client={client} />} />
          <Route path="/io/cases/:caseId" element={<div>Created Case View</div>} />
        </Routes>
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Crime Number/i), { target: { value: "CR-101/2026" } });
    fireEvent.change(screen.getByLabelText(/Incident Date/i), { target: { value: "2026-02-01" } });
    fireEvent.change(screen.getByLabelText(/Police Station/i), { target: { value: "Cyber PS" } });
    fireEvent.change(screen.getByLabelText(/District/i), { target: { value: "Metro" } });
    fireEvent.change(screen.getByLabelText(/Case Description/i), {
      target: { value: "Synthetic fraud description over ten chars." }
    });
    fireEvent.click(screen.getByRole("button", { name: /Create Case/i }));

    await waitFor(() => {
      expect(screen.getByText("Created Case View")).toBeInTheDocument();
    });
    expect(createCase).toHaveBeenCalledWith(
      expect.objectContaining({
        crime_number: "CR-101/2026",
        idempotency_key: expect.stringMatching(/^case-/)
      })
    );
  });

  it("renders CaseListPage filters and authorized case rows", async () => {
    const listCases = vi.fn().mockResolvedValue({
      items: [
        {
          id: "case-1",
          crime_number: "CR-200/2026",
          incident_date: "2026-01-10",
          police_station: "North PS",
          district: "North",
          status: "OPEN",
          version: 1,
          created_at: "2026-01-11T00:00:00Z",
          updated_at: "2026-01-11T00:00:00Z",
          last_activity_at: "2026-01-11T00:00:00Z",
          last_accessed_at: null
        }
      ],
      total: 1,
      page: 1,
      page_size: 10,
      total_pages: 1
    });
    const client = { listCases } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter>
        <CaseListPage client={client} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("CR-200/2026")).toBeInTheDocument();
    });
  });

  it("shows read-only state and reopen form for CLOSED cases on CaseDetailPage", async () => {
    const getCaseDetail = vi.fn().mockResolvedValue({
      id: "case-closed",
      crime_number: "CR-900/2026",
      incident_date: "2026-01-05",
      police_station: "Central PS",
      district: "Metro",
      description: "Closed synthetic case description.",
      status: "CLOSED",
      version: 3,
      created_by_id: "u1",
      created_by_username: "io_one",
      created_by_display_name: "Officer One",
      assigned_io_id: "u1",
      created_at: "2026-01-06T00:00:00Z",
      updated_at: "2026-01-08T00:00:00Z",
      last_activity_at: "2026-01-08T00:00:00Z",
      last_accessed_at: "2026-01-09T00:00:00Z",
      history: []
    });
    const client = { getCaseDetail } as unknown as CyberInvestApiClient;

    render(
      <MemoryRouter initialEntries={["/io/cases/case-closed"]}>
        <Routes>
          <Route path="/io/cases/:caseId" element={<CaseDetailPage client={client} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Closed Case Read-Only/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Reopen Case/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save Changes/i })).not.toBeInTheDocument();
  });
});
