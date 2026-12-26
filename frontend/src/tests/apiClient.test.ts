import { describe, expect, it, vi } from "vitest";

import { ApiClientError, CyberInvestApiClient } from "../services/apiClient";

describe("CyberInvestApiClient", () => {
  it("validates and returns a compliant health response", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "ok",
          liveness: "alive",
          readiness: "ready",
          application: "CyberInvest AI",
          version: "0.1.0",
          environment: "test",
          dependencies: {
            database: { status: "connected", detail: "Database connection verified." }
          }
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const client = new CyberInvestApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: mockFetch
    });

    const health = await client.getHealth();
    expect(health.status).toBe("ok");
    expect(health.dependencies.database.status).toBe("connected");
    expect(mockFetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/v1/health",
      expect.objectContaining({ method: "GET" })
    );
  });

  it("handles network failures safely with CONNECTION_FAILED", async () => {
    const mockFetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const client = new CyberInvestApiClient({ fetchImpl: mockFetch });

    await expect(client.getHealth()).rejects.toMatchObject({
      name: "ApiClientError",
      code: "CONNECTION_FAILED"
    });
  });

  it("handles HTTP error payloads and preserves correlation_id", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          error_code: "SERVICE_UNAVAILABLE",
          message: "Backend unavailable",
          correlation_id: "corr-xyz"
        }),
        { status: 503 }
      )
    );
    const client = new CyberInvestApiClient({ fetchImpl: mockFetch });

    try {
      await client.getHealth();
      expect.unreachable("Expected ApiClientError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiClientError);
      const apiErr = err as ApiClientError;
      expect(apiErr.code).toBe("SERVICE_UNAVAILABLE");
      expect(apiErr.correlationId).toBe("corr-xyz");
    }
  });

  it("rejects malformed health schemas", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ unexpected: true }), { status: 200 })
    );
    const client = new CyberInvestApiClient({ fetchImpl: mockFetch });

    await expect(client.getHealth()).rejects.toMatchObject({
      code: "INVALID_RESPONSE_SCHEMA"
    });
  });
});
