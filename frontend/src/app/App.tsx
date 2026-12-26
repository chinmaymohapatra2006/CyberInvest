import React from "react";
import { BrowserRouter } from "react-router-dom";

import { AuthProvider, useAuth } from "../features/auth/AuthContext";
import { LoginPage } from "../features/auth/LoginPage";
import { SessionLockScreen } from "../features/auth/SessionLockScreen";
import { useHealthStatus } from "../hooks/useHealthStatus";
import { AppShell } from "../layouts/AppShell";
import { apiClient, CyberInvestApiClient } from "../services/apiClient";
import { AppRoutes } from "./routes";

export interface AppProps {
  client?: CyberInvestApiClient;
}

const AuthenticatedGate: React.FC<{ client: CyberInvestApiClient }> = ({ client }) => {
  const { loading, authenticated, isLocked } = useAuth();
  const { data, loading: healthLoading, error: healthError, refresh } = useHealthStatus(client);

  if (loading) {
    return (
      <div className="auth-center">
        <div className="auth-card">
          <p>Verifying local session...</p>
        </div>
      </div>
    );
  }

  if (!authenticated) {
    return <LoginPage />;
  }

  if (isLocked) {
    return <SessionLockScreen />;
  }

  return (
    <AppShell
      healthData={data}
      healthLoading={healthLoading}
      healthError={healthError}
      onRefreshHealth={() => {
        void refresh();
      }}
    >
      <AppRoutes
        client={client}
        healthData={data}
        healthLoading={healthLoading}
        healthError={healthError}
      />
    </AppShell>
  );
};

export const App: React.FC<AppProps> = ({ client = apiClient }) => {
  return (
    <BrowserRouter
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true
      }}
    >
      <AuthProvider client={client}>
        <AuthenticatedGate client={client} />
      </AuthProvider>
    </BrowserRouter>
  );
};

export default App;
