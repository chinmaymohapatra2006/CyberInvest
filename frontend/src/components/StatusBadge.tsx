import React from "react";

export type BadgeTone = "ok" | "warn" | "error" | "neutral";

export interface StatusBadgeProps {
  tone: BadgeTone;
  label: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ tone, label }) => {
  return <span className={`badge badge--${tone}`}>{label}</span>;
};
