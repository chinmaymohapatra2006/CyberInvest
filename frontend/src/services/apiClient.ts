import type {
  AccountDetailResponse,
  AccountSummary,
  AnalysisJob,
  AnalysisJobDetailResponse,
  AnalysisParametersInput,
  AnalysisType,
  ApiErrorPayload,
  AuditListResponse,
  BootstrapStatusResponse,
  CaseDashboardSummary,
  CaseDetail,
  CaseLegalReference,
  CaseListResponse,
  CaseSortField,
  CaseStatus,
  ChatMessage,
  ChatSubmitResponse,
  ColumnMappingDTO,
  Conversation,
  DataQualityIssue,
  DocumentFormat,
  DocumentTemplate,
  DocumentType,
  EvidenceCategory,
  EvidenceClassification,
  EvidenceFile,
  EvidenceFileDetail,
  EvidenceListResponse,
  EvidenceSelectionResponse,
  FolderAssignment,
  FolderStateResponse,
  GeneratedDocument,
  GeneratedDocumentDetailResponse,
  GuidanceOverviewResponse,
  GuidancePriority,
  GuidanceQuestionResponse,
  GuidanceQuestionType,
  HealthResponse,
  IntegrityStatus,
  IoDashboardSummary,
  LegalPackageStatus,
  LegalProvisionDetailResponse,
  LegalSearchResult,
  MappingPreviewResponse,
  ModelStatusResponse,
  OcrCandidateFile,
  OcrCapabilitiesResponse,
  OcrJob,
  OcrLanguageSpec,
  OcrPageListResponse,
  OcrPageResult,
  OcrPageReviewStatus,
  OcrPreprocessingOptions,
  OcrReviewDecision,
  OcrReviewedVersion,
  ParsedRecordListResponse,
  ProcessingJob,
  RecommendationDetailResponse,
  RecommendationStatus,
  RegisteredToolDescriptor,
  RejectedRecordListResponse,
  ScanTask,
  SessionStatusResponse,
  UserRole,
  ValidationOutcome,
  VerifiedOcrExtract
} from "../types/api";

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";
const DEFAULT_TIMEOUT_MS = 8000;

export class ApiClientError extends Error {
  public readonly code: string;
  public readonly status: number | null;
  public readonly correlationId: string | null;

  constructor(
    code: string,
    message: string,
    status: number | null = null,
    correlationId: string | null = null
  ) {
    super(message);
    this.name = "ApiClientError";
    this.code = code;
    this.status = status;
    this.correlationId = correlationId;
  }
}

export interface ApiClientConfig {
  baseUrl?: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}

function isHealthResponse(payload: unknown): payload is HealthResponse {
  if (typeof payload !== "object" || payload === null) {
    return false;
  }
  const obj = payload as Record<string, unknown>;
  const deps = obj.dependencies as Record<string, unknown> | undefined;
  const db = deps?.database as Record<string, unknown> | undefined;
  return (
    (obj.status === "ok" || obj.status === "degraded") &&
    obj.liveness === "alive" &&
    (obj.readiness === "ready" || obj.readiness === "degraded") &&
    typeof obj.application === "string" &&
    typeof obj.version === "string" &&
    typeof obj.environment === "string" &&
    typeof db?.status === "string" &&
    typeof db?.detail === "string"
  );
}

export class CyberInvestApiClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch;
  // Kept strictly in process memory — never persisted in localStorage/sessionStorage.
  private csrfToken: string | null = null;
  private sessionSignalHandler: ((statusCode: number) => void) | null = null;

  constructor(config: ApiClientConfig = {}) {
    const envBase =
      typeof import.meta !== "undefined" && import.meta.env?.VITE_API_BASE_URL
        ? String(import.meta.env.VITE_API_BASE_URL)
        : DEFAULT_API_BASE_URL;
    this.baseUrl = (config.baseUrl ?? envBase).replace(/\/+$/, "");
    this.timeoutMs = config.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.fetchImpl = config.fetchImpl ?? ((...args) => globalThis.fetch(...args));
  }

  public setSessionSignalHandler(handler: ((statusCode: number) => void) | null): void {
    this.sessionSignalHandler = handler;
  }

  public clearCsrfToken(): void {
    this.csrfToken = null;
  }

  public getAuditExportUrl(): string {
    return `${this.baseUrl}/api/v1/admin/audit/export`;
  }

  public async getHealth(): Promise<HealthResponse> {
    const payload = await this.requestJson("GET", "/api/v1/health");
    if (!isHealthResponse(payload)) {
      throw new ApiClientError(
        "INVALID_RESPONSE_SCHEMA",
        "Backend health response did not match the expected contract."
      );
    }
    return payload;
  }

  public async getBootstrapStatus(): Promise<BootstrapStatusResponse> {
    return (await this.requestJson(
      "GET",
      "/api/v1/auth/bootstrap-status"
    )) as BootstrapStatusResponse;
  }

  public async bootstrapAdmin(payload: {
    setup_token: string;
    username: string;
    display_name: string;
    password: string;
  }): Promise<BootstrapStatusResponse> {
    return (await this.requestJson("POST", "/api/v1/auth/bootstrap", payload)) as BootstrapStatusResponse;
  }

  public async login(username: string, password: string): Promise<SessionStatusResponse> {
    const data = (await this.requestJson("POST", "/api/v1/auth/login", {
      username,
      password
    })) as SessionStatusResponse;
    this.csrfToken = data.csrf_token;
    return data;
  }

  public async getSession(): Promise<SessionStatusResponse> {
    const data = (await this.requestJson("GET", "/api/v1/auth/session", undefined, {
      suppressSessionSignal: true
    })) as SessionStatusResponse;
    if (data.csrf_token) {
      this.csrfToken = data.csrf_token;
    }
    return data;
  }

  public async unlockSession(password: string): Promise<SessionStatusResponse> {
    const data = (await this.requestJson("POST", "/api/v1/auth/unlock", {
      password
    })) as SessionStatusResponse;
    this.csrfToken = data.csrf_token;
    return data;
  }

  public async logout(): Promise<void> {
    try {
      await this.requestJson("POST", "/api/v1/auth/logout", undefined, {
        suppressSessionSignal: true
      });
    } finally {
      this.csrfToken = null;
    }
  }

  public async changeOwnPassword(
    currentPassword: string,
    newPassword: string
  ): Promise<SessionStatusResponse> {
    const data = (await this.requestJson("POST", "/api/v1/auth/change-password", {
      current_password: currentPassword,
      new_password: newPassword
    })) as SessionStatusResponse;
    this.csrfToken = data.csrf_token;
    return data;
  }

  public async getIoDashboard(): Promise<IoDashboardSummary> {
    return (await this.requestJson("GET", "/api/v1/io/dashboard")) as IoDashboardSummary;
  }

  public async getCaseDashboard(): Promise<CaseDashboardSummary> {
    return (await this.requestJson("GET", "/api/v1/cases/dashboard")) as CaseDashboardSummary;
  }

  public async listCases(params?: {
    search?: string;
    status?: CaseStatus | "";
    police_station?: string;
    district?: string;
    incident_date_from?: string;
    incident_date_to?: string;
    sort_by?: CaseSortField;
    sort_order?: "asc" | "desc";
    page?: number;
    page_size?: number;
  }): Promise<CaseListResponse> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.status) qs.set("status", params.status);
    if (params?.police_station) qs.set("police_station", params.police_station);
    if (params?.district) qs.set("district", params.district);
    if (params?.incident_date_from) qs.set("incident_date_from", params.incident_date_from);
    if (params?.incident_date_to) qs.set("incident_date_to", params.incident_date_to);
    if (params?.sort_by) qs.set("sort_by", params.sort_by);
    if (params?.sort_order) qs.set("sort_order", params.sort_order);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.page_size) qs.set("page_size", String(params.page_size));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return (await this.requestJson("GET", `/api/v1/cases${suffix}`)) as CaseListResponse;
  }

  public async createCase(payload: {
    crime_number: string;
    incident_date: string;
    police_station: string;
    district: string;
    description: string;
    idempotency_key?: string;
  }): Promise<CaseDetail> {
    return (await this.requestJson("POST", "/api/v1/cases", payload)) as CaseDetail;
  }

  public async getCaseDetail(caseId: string): Promise<CaseDetail> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}`
    )) as CaseDetail;
  }

  public async updateCase(
    caseId: string,
    payload: {
      expected_version: number;
      crime_number?: string;
      incident_date?: string;
      police_station?: string;
      district?: string;
      description?: string;
    }
  ): Promise<CaseDetail> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}`,
      payload
    )) as CaseDetail;
  }

  public async changeCaseStatus(
    caseId: string,
    payload: { expected_version: number; new_status: CaseStatus; reason?: string }
  ): Promise<CaseDetail> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/status`,
      payload
    )) as CaseDetail;
  }

  public async reopenCase(
    caseId: string,
    payload: {
      expected_version: number;
      target_status?: "OPEN" | "UNDER_INVESTIGATION";
      reason: string;
    }
  ): Promise<CaseDetail> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/reopen`,
      payload
    )) as CaseDetail;
  }

  public async getEvidenceFolder(caseId: string): Promise<FolderStateResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/folder`
    )) as FolderStateResponse;
  }

  public async assignEvidenceFolder(
    caseId: string,
    folderPath: string,
    confirmAssignment: boolean
  ): Promise<FolderAssignment> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/folder`,
      { folder_path: folderPath, confirm_assignment: confirmAssignment }
    )) as FolderAssignment;
  }

  public async reassignEvidenceFolder(
    caseId: string,
    folderPath: string,
    confirmReassignment: boolean,
    reason: string
  ): Promise<FolderAssignment> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/folder/reassign`,
      {
        folder_path: folderPath,
        confirm_reassignment: confirmReassignment,
        reason
      }
    )) as FolderAssignment;
  }

  public async startEvidenceScan(caseId: string, runAsync = true): Promise<ScanTask> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/scans`,
      { run_async: runAsync }
    )) as ScanTask;
  }

  public async listEvidenceScans(caseId: string): Promise<ScanTask[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/scans`
    )) as ScanTask[];
  }

  public async cancelEvidenceScan(caseId: string, scanId: string): Promise<ScanTask> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/scans/${encodeURIComponent(scanId)}/cancel`
    )) as ScanTask;
  }

  public async listEvidenceFiles(
    caseId: string,
    params?: {
      search?: string;
      category?: EvidenceCategory | "";
      classification?: EvidenceClassification | "";
      integrity_status?: IntegrityStatus | "";
      page?: number;
      page_size?: number;
    }
  ): Promise<EvidenceListResponse> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.category) qs.set("category", params.category);
    if (params?.classification) qs.set("classification", params.classification);
    if (params?.integrity_status) qs.set("integrity_status", params.integrity_status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.page_size) qs.set("page_size", String(params.page_size));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/files${suffix}`
    )) as EvidenceListResponse;
  }

  public async verifyEvidenceFile(
    caseId: string,
    fileId: string
  ): Promise<EvidenceFileDetail> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/files/${encodeURIComponent(fileId)}/verify`
    )) as EvidenceFileDetail;
  }

  public async acknowledgeEvidenceChange(
    caseId: string,
    fileId: string,
    reason: string
  ): Promise<EvidenceFile> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/files/${encodeURIComponent(fileId)}/acknowledge-change`,
      { reason }
    )) as EvidenceFile;
  }

  public async updateEvidenceClassification(
    caseId: string,
    fileId: string,
    classification: EvidenceClassification,
    action: "CONFIRM" | "CORRECT"
  ): Promise<EvidenceFile> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/files/${encodeURIComponent(fileId)}/classification`,
      { classification, action }
    )) as EvidenceFile;
  }

  public async setEvidenceSelections(
    caseId: string,
    evidenceFileIds: string[],
    selected: boolean
  ): Promise<EvidenceSelectionResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/evidence/selections`,
      { evidence_file_ids: evidenceFileIds, selected }
    )) as EvidenceSelectionResponse;
  }

  public async previewColumnMapping(
    caseId: string,
    fileId: string
  ): Promise<MappingPreviewResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/files/${encodeURIComponent(fileId)}/mapping-preview`,
      {}
    )) as MappingPreviewResponse;
  }

  public async saveColumnMapping(
    caseId: string,
    fileId: string,
    payload: { header_row_index: number; mappings: Record<string, string> }
  ): Promise<ColumnMappingDTO> {
    return (await this.requestJson(
      "PUT",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/files/${encodeURIComponent(fileId)}/mapping`,
      payload
    )) as ColumnMappingDTO;
  }

  public async startProcessingJob(
    caseId: string,
    payload: { evidence_file_ids: string[]; confirm_processing: boolean; run_async?: boolean }
  ): Promise<ProcessingJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/jobs`,
      payload
    )) as ProcessingJob;
  }

  public async listProcessingJobs(caseId: string): Promise<ProcessingJob[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/jobs`
    )) as ProcessingJob[];
  }

  public async getProcessingJob(caseId: string, jobId: string): Promise<ProcessingJob> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/jobs/${encodeURIComponent(jobId)}`
    )) as ProcessingJob;
  }

  public async cancelProcessingJob(caseId: string, jobId: string): Promise<ProcessingJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/jobs/${encodeURIComponent(jobId)}/cancel`,
      {}
    )) as ProcessingJob;
  }

  public async listParsedRecords(
    caseId: string,
    params: {
      category: EvidenceClassification;
      job_id?: string;
      evidence_file_id?: string;
      outcome?: ValidationOutcome | "";
      page?: number;
      page_size?: number;
    }
  ): Promise<ParsedRecordListResponse> {
    const qs = new URLSearchParams();
    qs.set("category", params.category);
    if (params.job_id) qs.set("job_id", params.job_id);
    if (params.evidence_file_id) qs.set("evidence_file_id", params.evidence_file_id);
    if (params.outcome) qs.set("outcome", params.outcome);
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/records?${qs.toString()}`
    )) as ParsedRecordListResponse;
  }

  public async listRejectedRecords(
    caseId: string,
    params?: {
      job_id?: string;
      evidence_file_id?: string;
      page?: number;
      page_size?: number;
    }
  ): Promise<RejectedRecordListResponse> {
    const qs = new URLSearchParams();
    if (params?.job_id) qs.set("job_id", params.job_id);
    if (params?.evidence_file_id) qs.set("evidence_file_id", params.evidence_file_id);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.page_size) qs.set("page_size", String(params.page_size));
    const query = qs.toString();
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/processing/rejected${query ? `?${query}` : ""}`
    )) as RejectedRecordListResponse;
  }

  public async getOcrCapabilities(): Promise<OcrCapabilitiesResponse> {
    return (await this.requestJson("GET", "/api/v1/ocr/capabilities")) as OcrCapabilitiesResponse;
  }

  public async listOcrCandidates(caseId: string): Promise<OcrCandidateFile[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/candidates`
    )) as OcrCandidateFile[];
  }

  public async startOcrJob(
    caseId: string,
    payload: {
      evidence_file_ids: string[];
      languages: OcrLanguageSpec;
      preprocessing: OcrPreprocessingOptions;
      confirm_ocr: boolean;
      run_async?: boolean;
    }
  ): Promise<OcrJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/jobs`,
      payload
    )) as OcrJob;
  }

  public async listOcrJobs(caseId: string): Promise<OcrJob[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/jobs`
    )) as OcrJob[];
  }

  public async getOcrJob(caseId: string, jobId: string): Promise<OcrJob> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/jobs/${encodeURIComponent(jobId)}`
    )) as OcrJob;
  }

  public async cancelOcrJob(caseId: string, jobId: string): Promise<OcrJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/jobs/${encodeURIComponent(jobId)}/cancel`,
      {}
    )) as OcrJob;
  }

  public async retryOcrJob(
    caseId: string,
    jobId: string,
    runAsync = false
  ): Promise<OcrJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/jobs/${encodeURIComponent(jobId)}/retry?run_async=${runAsync ? "true" : "false"}`,
      {}
    )) as OcrJob;
  }

  public async listOcrPages(
    caseId: string,
    params?: {
      job_id?: string;
      evidence_file_id?: string;
      low_confidence_only?: boolean;
      review_status?: OcrPageReviewStatus | "";
      page?: number;
      page_size?: number;
    }
  ): Promise<OcrPageListResponse> {
    const qs = new URLSearchParams();
    if (params?.job_id) qs.set("job_id", params.job_id);
    if (params?.evidence_file_id) qs.set("evidence_file_id", params.evidence_file_id);
    if (params?.low_confidence_only) qs.set("low_confidence_only", "true");
    if (params?.review_status) qs.set("review_status", params.review_status);
    if (params?.page) qs.set("page", String(params.page));
    if (params?.page_size) qs.set("page_size", String(params.page_size));
    const query = qs.toString();
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/pages${query ? `?${query}` : ""}`
    )) as OcrPageListResponse;
  }

  public async listOcrPageVersions(
    caseId: string,
    pageId: string
  ): Promise<OcrReviewedVersion[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/pages/${encodeURIComponent(pageId)}/versions`
    )) as OcrReviewedVersion[];
  }

  public async reviewOcrPage(
    caseId: string,
    pageId: string,
    payload: {
      decision: OcrReviewDecision;
      reviewed_text?: string | null;
      review_notes?: string | null;
    }
  ): Promise<OcrPageResult> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/pages/${encodeURIComponent(pageId)}/review`,
      payload
    )) as OcrPageResult;
  }

  public async listVerifiedOcrExtracts(
    caseId: string,
    params?: { evidence_file_id?: string; job_id?: string }
  ): Promise<VerifiedOcrExtract[]> {
    const qs = new URLSearchParams();
    if (params?.evidence_file_id) qs.set("evidence_file_id", params.evidence_file_id);
    if (params?.job_id) qs.set("job_id", params.job_id);
    const query = qs.toString();
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/ocr/verified-extracts${query ? `?${query}` : ""}`
    )) as VerifiedOcrExtract[];
  }

  public async getModelStatus(): Promise<ModelStatusResponse> {
    return (await this.requestJson("GET", "/api/v1/models/status")) as ModelStatusResponse;
  }

  public async listApprovedAgentTools(): Promise<RegisteredToolDescriptor[]> {
    return (await this.requestJson("GET", "/api/v1/agent/tools")) as RegisteredToolDescriptor[];
  }

  public async listConversations(caseId: string): Promise<Conversation[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/chat/conversations`
    )) as Conversation[];
  }

  public async createConversation(caseId: string, title: string): Promise<Conversation> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/chat/conversations`,
      { title }
    )) as Conversation;
  }

  public async listConversationMessages(
    caseId: string,
    conversationId: string
  ): Promise<ChatMessage[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/chat/conversations/${encodeURIComponent(conversationId)}/messages`
    )) as ChatMessage[];
  }

  public async submitConversationMessage(
    caseId: string,
    conversationId: string,
    payload: {
      message_text: string;
      requested_tool?: string | null;
      tool_arguments?: Record<string, unknown> | null;
      idempotency_key?: string | null;
    }
  ): Promise<ChatSubmitResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
      payload
    )) as ChatSubmitResponse;
  }

  public async listAccounts(params?: {
    search?: string;
    role?: UserRole | "";
    is_active?: boolean | "";
  }): Promise<AccountSummary[]> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.role) qs.set("role", params.role);
    if (params?.is_active !== undefined && params.is_active !== "") {
      qs.set("is_active", String(params.is_active));
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return (await this.requestJson("GET", `/api/v1/admin/accounts${suffix}`)) as AccountSummary[];
  }

  public async createAccount(payload: {
    username: string;
    display_name: string;
    password: string;
    role: UserRole;
    require_password_change: boolean;
  }): Promise<AccountSummary> {
    return (await this.requestJson(
      "POST",
      "/api/v1/admin/accounts",
      payload
    )) as AccountSummary;
  }

  public async getAccountDetail(userId: string): Promise<AccountDetailResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/admin/accounts/${encodeURIComponent(userId)}`
    )) as AccountDetailResponse;
  }

  public async deactivateAccount(
    userId: string,
    reauthPassword: string
  ): Promise<AccountSummary> {
    return (await this.requestJson(
      "POST",
      `/api/v1/admin/accounts/${encodeURIComponent(userId)}/deactivate`,
      { reauth_password: reauthPassword }
    )) as AccountSummary;
  }

  public async reactivateAccount(userId: string): Promise<AccountSummary> {
    return (await this.requestJson(
      "POST",
      `/api/v1/admin/accounts/${encodeURIComponent(userId)}/reactivate`
    )) as AccountSummary;
  }

  public async changeAccountRole(
    userId: string,
    newRole: UserRole,
    reauthPassword: string
  ): Promise<AccountSummary> {
    return (await this.requestJson(
      "POST",
      `/api/v1/admin/accounts/${encodeURIComponent(userId)}/role`,
      { new_role: newRole, reauth_password: reauthPassword }
    )) as AccountSummary;
  }

  public async resetAccountPassword(
    userId: string,
    temporaryPassword: string,
    reauthPassword: string
  ): Promise<AccountSummary> {
    return (await this.requestJson(
      "POST",
      `/api/v1/admin/accounts/${encodeURIComponent(userId)}/reset-password`,
      { temporary_password: temporaryPassword, reauth_password: reauthPassword }
    )) as AccountSummary;
  }

  public async listAuditEvents(params?: {
    event_type?: string;
    limit?: number;
  }): Promise<AuditListResponse> {
    const qs = new URLSearchParams();
    if (params?.event_type) qs.set("event_type", params.event_type);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return (await this.requestJson(
      "GET",
      `/api/v1/admin/audit/events${suffix}`
    )) as AuditListResponse;
  }

  public async runAnalysisJob(
    caseId: string,
    analysisType: AnalysisType,
    parameters: AnalysisParametersInput
  ): Promise<AnalysisJobDetailResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/analysis/jobs`,
      { analysis_type: analysisType, parameters }
    )) as AnalysisJobDetailResponse;
  }

  public async listAnalysisJobs(caseId: string, limit = 50): Promise<AnalysisJob[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/analysis/jobs?limit=${limit}`
    )) as AnalysisJob[];
  }

  public async getAnalysisJobDetail(
    caseId: string,
    jobId: string
  ): Promise<AnalysisJobDetailResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/analysis/jobs/${encodeURIComponent(jobId)}`
    )) as AnalysisJobDetailResponse;
  }

  public async cancelAnalysisJob(caseId: string, jobId: string): Promise<AnalysisJob> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/analysis/jobs/${encodeURIComponent(jobId)}/cancel`
    )) as AnalysisJob;
  }

  public async retryAnalysisJob(
    caseId: string,
    jobId: string
  ): Promise<AnalysisJobDetailResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/analysis/jobs/${encodeURIComponent(jobId)}/retry`
    )) as AnalysisJobDetailResponse;
  }

  public async runCrossCaseCorrelation(
    anchorCaseId: string,
    targetIdentifier?: string
  ): Promise<AnalysisJobDetailResponse> {
    return (await this.requestJson("POST", "/api/v1/analysis/cross-case", {
      anchor_case_id: anchorCaseId,
      target_identifier: targetIdentifier || null
    })) as AnalysisJobDetailResponse;
  }

  public async runGuidanceAssessment(
    caseId: string,
    focusQuestion?: GuidanceQuestionType | null
  ): Promise<GuidanceOverviewResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/assess`,
      { focus_question: focusQuestion ?? null }
    )) as GuidanceOverviewResponse;
  }

  public async getGuidanceOverview(caseId: string): Promise<GuidanceOverviewResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/overview`
    )) as GuidanceOverviewResponse;
  }

  public async getRecommendationDetail(
    caseId: string,
    recommendationId: string
  ): Promise<RecommendationDetailResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/recommendations/${encodeURIComponent(recommendationId)}`
    )) as RecommendationDetailResponse;
  }

  public async updateRecommendationStatus(
    caseId: string,
    recommendationId: string,
    status: Exclude<RecommendationStatus, "NEW">,
    explanation?: string
  ): Promise<RecommendationDetailResponse> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/recommendations/${encodeURIComponent(recommendationId)}/status`,
      { status, explanation: explanation || null }
    )) as RecommendationDetailResponse;
  }

  public async updateRecommendationPriority(
    caseId: string,
    recommendationId: string,
    priority: GuidancePriority,
    explanation: string
  ): Promise<RecommendationDetailResponse> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/recommendations/${encodeURIComponent(recommendationId)}/priority`,
      { priority, explanation }
    )) as RecommendationDetailResponse;
  }

  public async reviewInconsistency(
    caseId: string,
    issueId: string,
    decision: "VERIFIED" | "ACKNOWLEDGED" | "ESCALATED_FOR_FOLLOWUP",
    notes?: string
  ): Promise<DataQualityIssue> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/inconsistencies/${encodeURIComponent(issueId)}/review`,
      { decision, notes: notes || null }
    )) as DataQualityIssue;
  }

  public async askGuidanceQuestion(
    caseId: string,
    payload: { question_type?: GuidanceQuestionType; question_text?: string }
  ): Promise<GuidanceQuestionResponse> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/guidance/questions`,
      payload
    )) as GuidanceQuestionResponse;
  }

  public async searchLegalProvisions(params: {
    query?: string;
    act_code?: string;
    section_number?: string;
    topic?: string;
    incident_date?: string;
  }): Promise<LegalSearchResult[]> {
    const qs = new URLSearchParams();
    if (params.query) qs.set("query", params.query);
    if (params.act_code) qs.set("act_code", params.act_code);
    if (params.section_number) qs.set("section_number", params.section_number);
    if (params.topic) qs.set("topic", params.topic);
    if (params.incident_date) qs.set("incident_date", params.incident_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return (await this.requestJson(
      "GET",
      `/api/v1/legal/search${suffix}`
    )) as LegalSearchResult[];
  }

  public async getLegalProvisionDetail(
    provisionId: string,
    incidentDate?: string
  ): Promise<LegalProvisionDetailResponse> {
    const suffix = incidentDate ? `?incident_date=${encodeURIComponent(incidentDate)}` : "";
    return (await this.requestJson(
      "GET",
      `/api/v1/legal/provisions/${encodeURIComponent(provisionId)}${suffix}`
    )) as LegalProvisionDetailResponse;
  }

  public async listLegalPackageStatus(): Promise<LegalPackageStatus[]> {
    return (await this.requestJson("GET", "/api/v1/legal/packages/status")) as LegalPackageStatus[];
  }

  public async requestCaseLegalAdvisory(
    caseId: string,
    payload: {
      question_asked: string;
      selected_facts?: string[];
      legal_topic?: string | null;
      act_code?: string | null;
      section_number?: string | null;
    }
  ): Promise<CaseLegalReference[]> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/legal/advisory`,
      {
        question_asked: payload.question_asked,
        selected_facts: payload.selected_facts ?? [],
        legal_topic: payload.legal_topic ?? null,
        act_code: payload.act_code ?? null,
        section_number: payload.section_number ?? null
      }
    )) as CaseLegalReference[];
  }

  public async listCaseLegalReferences(caseId: string): Promise<CaseLegalReference[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/legal/references`
    )) as CaseLegalReference[];
  }

  public async markCaseLegalReview(
    caseId: string,
    referenceId: string,
    notes?: string
  ): Promise<CaseLegalReference> {
    return (await this.requestJson(
      "PATCH",
      `/api/v1/cases/${encodeURIComponent(caseId)}/legal/references/${encodeURIComponent(referenceId)}/mark-review`,
      { notes: notes || null }
    )) as CaseLegalReference;
  }

  public async listDocumentTemplates(): Promise<DocumentTemplate[]> {
    return (await this.requestJson("GET", "/api/v1/documents/templates")) as DocumentTemplate[];
  }

  public async createDocumentPreview(
    caseId: string,
    payload: {
      document_type: DocumentType;
      output_format: DocumentFormat;
      template_code: string;
      fields: Record<string, string>;
      selected_analysis_job_ids?: string[];
      selected_legal_reference_ids?: string[];
      selected_evidence_file_ids?: string[];
      sensitive_identifiers_confirmed?: boolean;
      include_confidential_case_details?: boolean;
    }
  ): Promise<GeneratedDocument> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/documents/preview`,
      payload
    )) as GeneratedDocument;
  }

  public async finalizeDocument(
    caseId: string,
    documentId: string,
    confirmFinalization = true
  ): Promise<GeneratedDocument> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/finalize`,
      { confirm_finalization: confirmFinalization }
    )) as GeneratedDocument;
  }

  public async regenerateDocumentVersion(
    caseId: string,
    documentId: string
  ): Promise<GeneratedDocument> {
    return (await this.requestJson(
      "POST",
      `/api/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/regenerate`
    )) as GeneratedDocument;
  }

  public async listCaseDocuments(caseId: string): Promise<GeneratedDocument[]> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/documents`
    )) as GeneratedDocument[];
  }

  public async getCaseDocumentDetail(
    caseId: string,
    documentId: string
  ): Promise<GeneratedDocumentDetailResponse> {
    return (await this.requestJson(
      "GET",
      `/api/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}`
    )) as GeneratedDocumentDetailResponse;
  }

  public getDocumentDownloadUrl(caseId: string, documentId: string): string {
    return `${this.baseUrl}/api/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/download`;
  }

  private async requestJson(
    method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
    path: string,
    body?: unknown,
    options?: { suppressSessionSignal?: boolean }
  ): Promise<unknown> {
    const controller = new AbortController();
    const timer = globalThis.setTimeout(() => controller.abort(), this.timeoutMs);

    const headers: Record<string, string> = {
      Accept: "application/json"
    };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (method !== "GET" && this.csrfToken) {
      headers["X-CSRF-Token"] = this.csrfToken;
    }

    try {
      const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        credentials: "include",
        signal: controller.signal
      });

      let parsed: unknown = null;
      const text = await response.text();
      if (text) {
        try {
          parsed = JSON.parse(text);
        } catch {
          throw new ApiClientError(
            "MALFORMED_JSON",
            "Backend returned a non-JSON response.",
            response.status
          );
        }
      }

      if (!response.ok) {
        if (
          !options?.suppressSessionSignal &&
          (response.status === 401 || response.status === 423) &&
          this.sessionSignalHandler
        ) {
          this.sessionSignalHandler(response.status);
        }
        const errObj = parsed as Partial<ApiErrorPayload> | null;
        throw new ApiClientError(
          errObj?.error_code ?? `HTTP_${response.status}`,
          errObj?.message ?? "Request failed.",
          response.status,
          errObj?.correlation_id ?? null
        );
      }

      return parsed;
    } catch (error) {
      if (error instanceof ApiClientError) {
        throw error;
      }
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new ApiClientError("REQUEST_TIMEOUT", "Request timed out.");
      }
      throw new ApiClientError(
        "CONNECTION_FAILED",
        "Unable to reach local CyberInvest AI backend."
      );
    } finally {
      globalThis.clearTimeout(timer);
    }
  }
}

export const apiClient = new CyberInvestApiClient();
