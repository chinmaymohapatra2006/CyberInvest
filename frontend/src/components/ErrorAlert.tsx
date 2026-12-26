import React from "react";

import type { ApiClientError } from "../services/apiClient";

export interface ErrorAlertProps {
  error: ApiClientError;
}

export const ErrorAlert: React.FC<ErrorAlertProps> = ({ error }) => {
  return (
    <div className="error-alert" role="alert">
      <strong>Connection / API Error ({error.code})</strong>
      <div>{error.message}</div>
      {error.correlationId ? (
        <div className="mono">Correlation ID: {error.correlationId}</div>
      ) : null}
    </div>
  );
};
