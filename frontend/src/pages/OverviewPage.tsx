import React from "react";

import { ErrorAlert } from "../components/ErrorAlert";
import { PlaceholderNotice } from "../components/PlaceholderNotice";
import { ReadinessTable } from "../features/system/ReadinessTable";
import type { ApiClientError } from "../services/apiClient";
import type { HealthResponse } from "../types/api";

export interface OverviewPageProps {
  healthData: HealthResponse | null;
  healthLoading: boolean;
  healthError: ApiClientError | null;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  healthData,
  healthLoading,
  healthError
}) => {
  return (
    <>
      <section className="panel">
        <h3 className="panel-title">Backend &amp; Database Connectivity</h3>
        <p className="panel-subtitle">
          Live status retrieved from <span className="mono">/api/v1/health</span> via the
          centralized API client.
        </p>

        {healthLoading ? <p>Checking local backend readiness...</p> : null}
        {!healthLoading && healthError ? <ErrorAlert error={healthError} /> : null}
        {!healthLoading && !healthError && healthData ? (
          <ReadinessTable data={healthData} />
        ) : null}
      </section>

      <section className="panel">
        <h3 className="panel-title">Foundation Stage Scope</h3>
        <PlaceholderNotice
          title="Development-Stage Foundation"
          description="Authentication, role enforcement, case management, evidence hashing/parsing, audit logs, and local AI model integration are intentionally not implemented in this scaffolding stage."
        />
      </section>
    </>
  );
};
