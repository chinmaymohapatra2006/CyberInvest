import React from "react";

import type { ApiClientError } from "../services/apiClient";
import type { HealthResponse } from "../types/api";
import { StatusBadge } from "./StatusBadge";

export interface ConnectionBannerProps {
  data: HealthResponse | null;
  loading: boolean;
  error: ApiClientError | null;
  onRefresh: () => void;
}

export const ConnectionBanner: React.FC<ConnectionBannerProps> = ({
  data,
  loading,
  error,
  onRefresh
}) => {
  let badgeTone: "ok" | "warn" | "error" | "neutral" = "neutral";
  let badgeLabel = "Checking...";

  if (loading) {
    badgeTone = "neutral";
    badgeLabel = "Checking Backend";
  } else if (error) {
    badgeTone = "error";
    badgeLabel = "Backend Offline";
  } else if (data?.readiness === "ready") {
    badgeTone = "ok";
    badgeLabel = "Backend & DB Ready";
  } else if (data) {
    badgeTone = "warn";
    badgeLabel = "Backend Live / DB Degraded";
  }

  return (
    <div className="readiness-bar" role="status" aria-live="polite">
      <StatusBadge tone={badgeTone} label={badgeLabel} />
      <button
        type="button"
        className="btn"
        onClick={onRefresh}
        disabled={loading}
      >
        {loading ? "Checking..." : "Refresh Status"}
      </button>
    </div>
  );
};
