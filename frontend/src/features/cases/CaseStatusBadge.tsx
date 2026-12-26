import React from "react";

import { BadgeTone, StatusBadge } from "../../components/StatusBadge";
import type { CaseStatus } from "../../types/api";

const STATUS_META: Record<CaseStatus, { tone: BadgeTone; label: string }> = {
  OPEN: { tone: "ok", label: "OPEN" },
  UNDER_INVESTIGATION: { tone: "warn", label: "UNDER INVESTIGATION" },
  ON_HOLD: { tone: "neutral", label: "ON HOLD" },
  CLOSED: { tone: "error", label: "CLOSED" }
};

export interface CaseStatusBadgeProps {
  status: CaseStatus;
}

export const CaseStatusBadge: React.FC<CaseStatusBadgeProps> = ({ status }) => {
  const meta = STATUS_META[status] ?? { tone: "neutral", label: status };
  return <StatusBadge tone={meta.tone} label={meta.label} />;
};
