import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";
import type { CaseListResponse, CaseSortField, CaseStatus } from "../../types/api";
import { CaseStatusBadge } from "./CaseStatusBadge";

export interface CaseListPageProps {
  client: CyberInvestApiClient;
}

export const CaseListPage: React.FC<CaseListPageProps> = ({ client }) => {
  const [data, setData] = useState<CaseListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<CaseStatus | "">("");
  const [policeStation, setPoliceStation] = useState("");
  const [district, setDistrict] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortBy, setSortBy] = useState<CaseSortField>("last_activity_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  const loadCases = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await client.listCases({
        search: search.trim() || undefined,
        status: status || undefined,
        police_station: policeStation.trim() || undefined,
        district: district.trim() || undefined,
        incident_date_from: dateFrom || undefined,
        incident_date_to: dateTo || undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: 10
      });
      setData(res);
    } catch (err) {
      setData(null);
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CASE_LIST_FAILED", "Failed to load authorized cases.")
      );
    } finally {
      setLoading(false);
    }
  }, [client, search, status, policeStation, district, dateFrom, dateTo, sortBy, sortOrder, page]);

  useEffect(() => {
    void loadCases();
  }, [loadCases]);

  const handleApplyFilters = (event: React.FormEvent) => {
    event.preventDefault();
    setPage(1);
    void loadCases();
  };

  return (
    <section className="panel">
      <div className="toolbar-row" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
        <div>
          <h3 className="panel-title" style={{ marginBottom: "0.2rem" }}>
            Authorized Cases
          </h3>
          <p className="panel-subtitle" style={{ marginBottom: 0 }}>
            Results are strictly scoped to cases assigned to your officer account.
          </p>
        </div>
        <Link className="btn-primary" to="/io/cases/new" style={{ textDecoration: "none" }}>
          New Case
        </Link>
      </div>

      <form className="form-stack" onSubmit={handleApplyFilters} style={{ marginBottom: "1rem" }}>
        <div className="grid-two">
          <label className="form-field">
            Search
            <input
              type="search"
              className="input-control"
              placeholder="Crime number, station, district, description..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <label className="form-field">
            Status
            <select
              className="input-control"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value as CaseStatus | "");
                setPage(1);
              }}
            >
              <option value="">All Statuses</option>
              <option value="OPEN">Open</option>
              <option value="UNDER_INVESTIGATION">Under Investigation</option>
              <option value="ON_HOLD">On Hold</option>
              <option value="CLOSED">Closed</option>
            </select>
          </label>
          <label className="form-field">
            Police Station
            <input
              type="text"
              className="input-control"
              value={policeStation}
              onChange={(e) => setPoliceStation(e.target.value)}
            />
          </label>
          <label className="form-field">
            District
            <input
              type="text"
              className="input-control"
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
            />
          </label>
          <label className="form-field">
            Incident From
            <input
              type="date"
              className="input-control"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
          </label>
          <label className="form-field">
            Incident To
            <input
              type="date"
              className="input-control"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
          </label>
        </div>

        <div className="toolbar-row">
          <label className="form-field" style={{ flexDirection: "row", alignItems: "center" }}>
            Sort By
            <select
              className="input-control"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as CaseSortField)}
            >
              <option value="last_activity_at">Last Activity</option>
              <option value="created_at">Created Date</option>
              <option value="incident_date">Incident Date</option>
              <option value="crime_number">Crime Number</option>
              <option value="status">Status</option>
            </select>
          </label>
          <select
            className="input-control"
            style={{ width: "auto" }}
            aria-label="Sort direction"
            value={sortOrder}
            onChange={(e) => setSortOrder(e.target.value as "asc" | "desc")}
          >
            <option value="desc">Descending</option>
            <option value="asc">Ascending</option>
          </select>
          <button type="submit" className="btn">
            Apply Filters
          </button>
        </div>
      </form>

      {error ? <ErrorAlert error={error} /> : null}
      {loading ? <p>Loading authorized cases...</p> : null}

      {data && !loading ? (
        <>
          <table className="data-table">
            <thead>
              <tr>
                <th>Crime Number</th>
                <th>Police Station</th>
                <th>District</th>
                <th>Incident Date</th>
                <th>Status</th>
                <th>Last Activity</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 ? (
                <tr>
                  <td colSpan={6}>No matching authorized cases found.</td>
                </tr>
              ) : (
                data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">
                      <Link to={`/io/cases/${item.id}`}>{item.crime_number}</Link>
                    </td>
                    <td>{item.police_station}</td>
                    <td>{item.district}</td>
                    <td className="mono">{item.incident_date}</td>
                    <td>
                      <CaseStatusBadge status={item.status} />
                    </td>
                    <td className="mono">{item.last_activity_at}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          <div className="toolbar-row" style={{ marginTop: "0.85rem", justifyContent: "space-between" }}>
            <span className="mono">
              Total: {data.total} | Page {data.page} of {data.total_pages}
            </span>
            <div className="toolbar-row">
              <button
                type="button"
                className="btn"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
};
