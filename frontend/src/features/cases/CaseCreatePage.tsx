import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ErrorAlert } from "../../components/ErrorAlert";
import { ApiClientError, CyberInvestApiClient } from "../../services/apiClient";

export interface CaseCreatePageProps {
  client: CyberInvestApiClient;
}

function generateIdempotencyKey(): string {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return `case-${globalThis.crypto.randomUUID()}`;
  }
  return `case-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export const CaseCreatePage: React.FC<CaseCreatePageProps> = ({ client }) => {
  const navigate = useNavigate();
  const [crimeNumber, setCrimeNumber] = useState("");
  const [incidentDate, setIncidentDate] = useState("");
  const [policeStation, setPoliceStation] = useState("");
  const [district, setDistrict] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [validationMsg, setValidationMsg] = useState<string | null>(null);

  // Stable key per form attempt prevents accidental duplicate submissions on retry/double-click.
  const idempotencyKey = useMemo(() => generateIdempotencyKey(), []);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setError(null);
    setValidationMsg(null);

    if (description.trim().length < 10) {
      setValidationMsg("Case description must be at least 10 characters.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await client.createCase({
        crime_number: crimeNumber,
        incident_date: incidentDate,
        police_station: policeStation,
        district,
        description,
        idempotency_key: idempotencyKey
      });
      navigate(`/io/cases/${created.id}`);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("CASE_CREATE_FAILED", "Failed to create case.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="panel">
      <h3 className="panel-title">Create Investigation Case</h3>
      <p className="panel-subtitle">
        New cases begin in <strong>OPEN</strong> status and are strictly scoped to your
        authorized Investigating Officer account.
      </p>

      {validationMsg ? (
        <div className="error-alert" role="alert">
          {validationMsg}
        </div>
      ) : null}
      {error ? <ErrorAlert error={error} /> : null}

      <form className="form-stack" onSubmit={(e) => void handleSubmit(e)}>
        <div className="grid-two">
          <label className="form-field">
            Crime Number
            <input
              type="text"
              className="input-control"
              placeholder="e.g. CR-104/2026"
              value={crimeNumber}
              onChange={(e) => setCrimeNumber(e.target.value)}
              disabled={submitting}
              required
            />
          </label>
          <label className="form-field">
            Incident Date
            <input
              type="date"
              className="input-control"
              value={incidentDate}
              onChange={(e) => setIncidentDate(e.target.value)}
              disabled={submitting}
              required
            />
          </label>
          <label className="form-field">
            Police Station
            <input
              type="text"
              className="input-control"
              value={policeStation}
              onChange={(e) => setPoliceStation(e.target.value)}
              disabled={submitting}
              required
            />
          </label>
          <label className="form-field">
            District
            <input
              type="text"
              className="input-control"
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              disabled={submitting}
              required
            />
          </label>
        </div>

        <label className="form-field">
          Case Description
          <textarea
            className="input-control"
            rows={5}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            disabled={submitting}
            required
          />
        </label>

        <div className="toolbar-row">
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Creating Case..." : "Create Case"}
          </button>
        </div>
      </form>
    </section>
  );
};
