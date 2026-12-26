import { useCallback, useEffect, useState } from "react";

import { apiClient, ApiClientError, CyberInvestApiClient } from "../services/apiClient";
import type { HealthResponse } from "../types/api";

export interface UseHealthStatusState {
  data: HealthResponse | null;
  loading: boolean;
  error: ApiClientError | null;
  refresh: () => Promise<void>;
}

export function useHealthStatus(
  client: CyberInvestApiClient = apiClient
): UseHealthStatusState {
  const [data, setData] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await client.getHealth();
      setData(result);
    } catch (err) {
      setData(null);
      if (err instanceof ApiClientError) {
        setError(err);
      } else {
        setError(
          new ApiClientError(
            "UNKNOWN_ERROR",
            "Unexpected error while checking backend readiness."
          )
        );
      }
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, loading, error, refresh };
}
