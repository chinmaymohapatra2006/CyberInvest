import React from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { AccountsPage } from "../features/admin/AccountsPage";
import { AdminDashboardPage } from "../features/admin/AdminDashboardPage";
import { AuditLogsPage } from "../features/admin/AuditLogsPage";
import { useAuth } from "../features/auth/AuthContext";
import { ChangePasswordPanel } from "../features/auth/ChangePasswordPanel";
import { CaseCreatePage } from "../features/cases/CaseCreatePage";
import { CaseDetailPage } from "../features/cases/CaseDetailPage";
import { CaseListPage } from "../features/cases/CaseListPage";
import { CaseAnalysisPage } from "../features/analysis/CaseAnalysisPage";
import { CaseChatPage } from "../features/chat/CaseChatPage";
import { CaseDocumentsPage } from "../features/documents/CaseDocumentsPage";
import { CaseEvidencePage } from "../features/evidence/CaseEvidencePage";
import { CaseGuidancePage } from "../features/guidance/CaseGuidancePage";
import { CaseLegalPage } from "../features/legal/CaseLegalPage";
import { CaseOcrPage } from "../features/ocr/CaseOcrPage";
import { CaseProcessingPage } from "../features/parsing/CaseProcessingPage";
import { IoDashboardPage } from "../features/io/IoDashboardPage";
import { OverviewPage } from "../pages/OverviewPage";
import type { ApiClientError, CyberInvestApiClient } from "../services/apiClient";
import type { HealthResponse } from "../types/api";

export interface AppRoutesProps {
  client: CyberInvestApiClient;
  healthData: HealthResponse | null;
  healthLoading: boolean;
  healthError: ApiClientError | null;
}

export const AppRoutes: React.FC<AppRoutesProps> = ({
  client,
  healthData,
  healthLoading,
  healthError
}) => {
  const { user } = useAuth();
  const homePath = user?.role === "ADMIN" ? "/admin" : "/io";

  return (
    <Routes>
      <Route path="/" element={<Navigate to={homePath} replace />} />
      <Route
        path="/io"
        element={
          user?.role === "IO" ? (
            <IoDashboardPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases"
        element={
          user?.role === "IO" ? (
            <CaseListPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/new"
        element={
          user?.role === "IO" ? (
            <CaseCreatePage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId"
        element={
          user?.role === "IO" ? (
            <CaseDetailPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/evidence"
        element={
          user?.role === "IO" ? (
            <CaseEvidencePage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/processing"
        element={
          user?.role === "IO" ? (
            <CaseProcessingPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/ocr"
        element={
          user?.role === "IO" ? (
            <CaseOcrPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/chat"
        element={
          user?.role === "IO" ? (
            <CaseChatPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/analysis"
        element={
          user?.role === "IO" ? (
            <CaseAnalysisPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/guidance"
        element={
          user?.role === "IO" ? (
            <CaseGuidancePage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/legal"
        element={
          user?.role === "IO" ? (
            <CaseLegalPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/io/cases/:caseId/documents"
        element={
          user?.role === "IO" ? (
            <CaseDocumentsPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/admin"
        element={
          user?.role === "ADMIN" ? (
            <AdminDashboardPage />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/admin/accounts"
        element={
          user?.role === "ADMIN" ? (
            <AccountsPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route
        path="/admin/audit"
        element={
          user?.role === "ADMIN" ? (
            <AuditLogsPage client={client} />
          ) : (
            <Navigate to={homePath} replace />
          )
        }
      />
      <Route path="/password" element={<ChangePasswordPanel client={client} />} />
      <Route
        path="/system"
        element={
          <OverviewPage
            healthData={healthData}
            healthLoading={healthLoading}
            healthError={healthError}
          />
        }
      />
      <Route path="*" element={<Navigate to={homePath} replace />} />
    </Routes>
  );
};
