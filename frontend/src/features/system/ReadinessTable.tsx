import React from "react";

import type { HealthResponse } from "../../types/api";
import { formatEnvironmentLabel } from "../../utils/format";
import { StatusBadge } from "../../components/StatusBadge";

export interface ReadinessTableProps {
  data: HealthResponse;
}

export const ReadinessTable: React.FC<ReadinessTableProps> = ({ data }) => {
  const dbStatus = data.dependencies.database.status;
  const dbTone =
    dbStatus === "connected"
      ? "ok"
      : dbStatus === "unavailable"
        ? "error"
        : "warn";

  return (
    <table className="data-table">
      <thead>
        <tr>
          <th>Subsystem</th>
          <th>Status</th>
          <th>Detail</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Backend Process (Liveness)</td>
          <td>
            <StatusBadge tone="ok" label={data.liveness.toUpperCase()} />
          </td>
          <td className="mono">
            {data.application} v{data.version} ({formatEnvironmentLabel(data.environment)})
          </td>
        </tr>
        <tr>
          <td>Overall Dependency Readiness</td>
          <td>
            <StatusBadge
              tone={data.readiness === "ready" ? "ok" : "warn"}
              label={data.readiness.toUpperCase()}
            />
          </td>
          <td>API reachable on configured local loopback endpoint.</td>
        </tr>
        <tr>
          <td>Local PostgreSQL Database</td>
          <td>
            <StatusBadge tone={dbTone} label={dbStatus.toUpperCase()} />
          </td>
          <td>{data.dependencies.database.detail}</td>
        </tr>
      </tbody>
    </table>
  );
};
