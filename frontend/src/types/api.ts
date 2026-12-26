export type UserRole = "IO" | "ADMIN";

export interface ApiErrorPayload {
  error_code: string;
  message: string;
  correlation_id?: string | null;
}

export interface DatabaseDependencyStatus {
  status: "connected" | "unavailable" | "not_configured" | "disabled";
  detail: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  liveness: "alive";
  readiness: "ready" | "degraded";
  application: string;
  version: string;
  environment: string;
  dependencies: {
    database: DatabaseDependencyStatus;
  };
}

export interface BootstrapStatusResponse {
  bootstrap_required: boolean;
}

export interface AuthenticatedUser {
  user_id: string;
  username: string;
  display_name: string;
  role: UserRole;
  must_change_password: boolean;
}

export interface SessionStatusResponse {
  authenticated: boolean;
  is_locked: boolean;
  user: AuthenticatedUser;
  csrf_token: string | null;
  last_activity_at: string;
  expires_at: string;
  inactivity_lock_seconds: number;
}

export interface AccountSummary {
  id: string;
  username: string;
  display_name: string;
  role: UserRole;
  is_active: boolean;
  must_change_password: boolean;
  failed_login_count: number;
  locked_until: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditEventRecord {
  sequence_no: number;
  occurred_at: string;
  actor_id: string | null;
  actor_role: string;
  attempted_username: string | null;
  event_type: string;
  result: string;
  target_user_id: string | null;
  metadata: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
}

export interface AccountDetailResponse {
  account: AccountSummary;
  history: AuditEventRecord[];
}

export interface AuditListResponse {
  chain_valid: boolean;
  checked_count: number;
  broken_sequence_no: number | null;
  events: AuditEventRecord[];
}

export interface IoDashboardSummary {
  officer_username: string;
  officer_display_name: string;
  role: UserRole;
  case_module_status: string;
  evidence_module_status: string;
  chat_module_status: string;
  reports_module_status: string;
}

export type CaseStatus = "OPEN" | "UNDER_INVESTIGATION" | "ON_HOLD" | "CLOSED";

export type CaseSortField =
  | "last_activity_at"
  | "created_at"
  | "updated_at"
  | "incident_date"
  | "crime_number"
  | "status";

export interface CaseSummary {
  id: string;
  crime_number: string;
  incident_date: string;
  police_station: string;
  district: string;
  status: CaseStatus;
  version: number;
  created_at: string;
  updated_at: string;
  last_activity_at: string;
  last_accessed_at: string | null;
}

export interface CaseHistoryEvent {
  id: string;
  case_id: string;
  actor_id: string;
  actor_username: string;
  event_type: string;
  occurred_at: string;
  summary: string;
  changes: Record<string, unknown>;
  result: string;
}

export interface CaseDetail {
  id: string;
  crime_number: string;
  incident_date: string;
  police_station: string;
  district: string;
  description: string;
  status: CaseStatus;
  version: number;
  created_by_id: string;
  created_by_username: string;
  created_by_display_name: string;
  assigned_io_id: string;
  created_at: string;
  updated_at: string;
  last_activity_at: string;
  last_accessed_at: string | null;
  history: CaseHistoryEvent[];
}

export interface CaseListResponse {
  items: CaseSummary[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CaseDashboardSummary {
  total_cases: number;
  open_cases: number;
  under_investigation_cases: number;
  on_hold_cases: number;
  closed_cases: number;
  recent_cases: CaseSummary[];
}

export type EvidenceCategory =
  | "CSV"
  | "XLSX"
  | "XLS"
  | "PDF"
  | "IMAGE"
  | "TEXT"
  | "UNSUPPORTED";

export type SignatureStatus = "MATCH" | "MISMATCH" | "UNKNOWN";

export type IntegrityStatus =
  | "MATCH"
  | "CHANGED"
  | "MISSING"
  | "UNREADABLE"
  | "VERIFICATION_ERROR"
  | "NOT_HASHED";

export type InventoryStatus = "INVENTORIED" | "WARNING" | "ERROR" | "MISSING";

export type EvidenceClassification = "CDR" | "IPDR" | "CAF" | "BANK" | "OTHER";

export type ClassificationSource =
  | "SYSTEM_SUGGESTION"
  | "IO_CONFIRMED"
  | "IO_CORRECTED";

export type ScanTaskStatus =
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "COMPLETED_WITH_WARNINGS"
  | "FAILED"
  | "CANCELLED";

export interface FolderAssignment {
  id: string;
  case_id: string;
  folder_name: string;
  assigned_by_id: string;
  assigned_by_username: string;
  assigned_at: string;
  assignment_status: "ACTIVE" | "SUPERSEDED";
  previous_assignment_id: string | null;
  reassignment_reason: string | null;
  superseded_at: string | null;
}

export interface FolderStateResponse {
  case_id: string;
  active_assignment: FolderAssignment | null;
  history: FolderAssignment[];
}

export interface ScanTask {
  id: string;
  case_id: string;
  folder_assignment_id: string;
  initiated_by_id: string;
  status: ScanTaskStatus;
  total_discovered: number;
  processed_count: number;
  warning_count: number;
  error_count: number;
  total_bytes_hashed: number;
  cancel_requested: boolean;
  summary_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface EvidenceFile {
  id: string;
  case_id: string;
  folder_assignment_id: string;
  relative_path: string;
  filename: string;
  file_extension: string;
  detected_category: EvidenceCategory;
  signature_status: SignatureStatus;
  pdf_text_capability: string | null;
  size_bytes: number;
  file_modified_at: string | null;
  initial_scan_at: string;
  baseline_sha256: string | null;
  latest_sha256: string | null;
  integrity_status: IntegrityStatus;
  inventory_status: InventoryStatus;
  warning_detail: string | null;
  classification: EvidenceClassification;
  classification_source: ClassificationSource;
  requires_change_acknowledgement: boolean;
  is_selected: boolean;
}

export interface HashObservation {
  id: string;
  evidence_file_id: string;
  case_id: string;
  scan_task_id: string | null;
  algorithm: string;
  hash_value: string | null;
  file_size_bytes: number | null;
  duration_ms: number;
  observed_at: string;
  observed_by_id: string;
  observation_kind: "INITIAL_BASELINE" | "RESCAN" | "REVERIFY";
  verification_result: IntegrityStatus;
  detail: string | null;
}

export interface EvidenceFileDetail {
  file: EvidenceFile;
  observations: HashObservation[];
}

export interface EvidenceListResponse {
  items: EvidenceFile[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  selected_count: number;
  changed_count: number;
}

export interface EvidenceSelectionResponse {
  case_id: string;
  updated_count: number;
  selected: boolean;
}

export type ValidationOutcome =
  | "ACCEPTED"
  | "ACCEPTED_WITH_WARNINGS"
  | "REJECTED"
  | "NEEDS_REVIEW";

export type ProcessingJobStatus =
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "COMPLETED_WITH_WARNINGS"
  | "FAILED"
  | "CANCELLED";

export interface MappingPreviewResponse {
  evidence_file_id: string;
  case_id: string;
  classification: EvidenceClassification;
  header_row_index: number;
  detected_headers: string[];
  suggested_mappings: Record<string, string>;
  confidence: Record<string, string>;
  reasons: Record<string, string>;
  ambiguous_fields: string[];
  saved_mapping_id: string | null;
  saved_mapping_version: number | null;
  saved_mappings: Record<string, string> | null;
}

export interface ColumnMappingDTO {
  id: string;
  case_id: string;
  evidence_file_id: string;
  category: EvidenceClassification;
  mapping_version: number;
  header_row_index: number;
  detected_headers: string[];
  mappings: Record<string, string>;
  ambiguous_fields: string[];
  is_confirmed: boolean;
  confirmed_at: string | null;
}

export interface ProcessingFileSummary {
  id: string;
  evidence_file_id: string;
  parser_name: string;
  parser_version: string;
  mapping_id: string | null;
  mapping_version: number | null;
  status: string;
  integrity_verified_sha256: string | null;
  rows_read: number;
  accepted_count: number;
  warning_count: number;
  rejected_count: number;
  needs_review_count: number;
  duration_ms: number;
  message: string | null;
}

export interface ProcessingWarning {
  id: string;
  evidence_file_id: string;
  source_row_number: number | null;
  source_page_number: number | null;
  warning_code: string;
  message: string;
  created_at: string;
}

export interface ProcessingJob {
  id: string;
  case_id: string;
  initiated_by_id: string;
  status: ProcessingJobStatus;
  total_files: number;
  processed_files: number;
  failed_files: number;
  total_rows_read: number;
  accepted_rows: number;
  accepted_with_warnings_rows: number;
  rejected_rows: number;
  needs_review_rows: number;
  cancel_requested: boolean;
  duration_ms: number;
  summary_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  file_summaries: ProcessingFileSummary[];
  warnings: ProcessingWarning[];
}

export interface ParsedRecord {
  id: string;
  case_id: string;
  job_id: string;
  evidence_file_id: string;
  category: EvidenceClassification;
  source_filename: string;
  source_relative_path: string;
  source_row_number: number | null;
  source_page_number: number | null;
  parser_name: string;
  parser_version: string;
  source_sha256: string;
  processed_at: string;
  validation_outcome: ValidationOutcome;
  validation_notes: string | null;
  fields: Record<string, unknown>;
  extra_fields: Record<string, unknown>;
}

export interface ParsedRecordListResponse {
  items: ParsedRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface RejectedRecord {
  id: string;
  case_id: string;
  job_id: string;
  evidence_file_id: string;
  source_filename: string;
  source_relative_path: string;
  source_row_number: number | null;
  source_page_number: number | null;
  parser_name: string;
  parser_version: string;
  source_sha256: string;
  processed_at: string;
  outcome: string;
  validation_rule: string;
  reason: string;
  raw_preview: Record<string, unknown>;
}

export interface RejectedRecordListResponse {
  items: RejectedRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export type OcrLanguageSpec = "eng" | "tam" | "eng+tam" | "tam+eng";
export type OcrJobStatus =
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "COMPLETED_WITH_WARNINGS"
  | "FAILED"
  | "CANCELLED";
export type OcrPageReviewStatus = "UNREVIEWED" | "PENDING_REVIEW" | "ACCEPTED" | "REJECTED";
export type OcrReviewDecision = "ACCEPTED" | "REJECTED" | "CORRECTED";

export interface OcrLanguageOption {
  code: string;
  display_name: string;
  available: boolean;
  missing_packs: string[];
  detail: string;
}

export interface OcrCapabilitiesResponse {
  engine_name: string;
  engine_available: boolean;
  engine_version: string | null;
  license_name: string;
  installed_packs: string[];
  languages: OcrLanguageOption[];
  low_confidence_threshold: number;
  install_guidance: string | null;
}

export interface OcrCandidateFile {
  evidence_file_id: string;
  filename: string;
  relative_path: string;
  detected_category: EvidenceCategory;
  classification: EvidenceClassification;
  pdf_text_capability: string | null;
  integrity_status: IntegrityStatus;
  is_selected: boolean;
  ocr_status_hint: "NEEDS_OCR" | "OCR_OPTIONAL" | "NOT_APPLICABLE";
  reason: string;
  supported_for_ocr: boolean;
}

export interface OcrPreprocessingOptions {
  grayscale: boolean;
  auto_contrast: boolean;
  denoise: boolean;
  binarize: boolean;
  rotate_degrees: 0 | 90 | 180 | 270;
}

export interface OcrWarning {
  id: string;
  evidence_file_id: string;
  page_number: number | null;
  warning_code: string;
  message: string;
  created_at: string;
}

export interface OcrJob {
  id: string;
  case_id: string;
  initiated_by_id: string;
  status: OcrJobStatus;
  ocr_engine_name: string;
  ocr_engine_version: string;
  requested_languages: string;
  low_confidence_threshold: number;
  preprocessing_options: string[];
  total_files: number;
  processed_files: number;
  failed_files: number;
  total_pages: number;
  processed_pages: number;
  low_confidence_pages: number;
  failed_pages: number;
  cancel_requested: boolean;
  duration_ms: number;
  summary_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  warnings: OcrWarning[];
}

export interface OcrPageResult {
  id: string;
  case_id: string;
  job_id: string;
  evidence_file_id: string;
  source_filename: string;
  source_relative_path: string;
  source_sha256: string;
  page_number: number;
  ocr_engine_name: string;
  ocr_engine_version: string;
  language_config: string;
  preprocessing_applied: string[];
  output_label: string;
  extracted_text: string;
  confidence_score: number | null;
  is_low_confidence: boolean;
  processing_status: string;
  warning_detail: string | null;
  error_detail: string | null;
  duration_ms: number;
  processed_at: string;
  review_status: OcrPageReviewStatus;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  latest_reviewed_text: string | null;
  reviewed_version_count: number;
}

export interface OcrPageListResponse {
  items: OcrPageResult[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OcrReviewedVersion {
  id: string;
  case_id: string;
  ocr_page_result_id: string;
  version_number: number;
  decision: OcrReviewDecision;
  reviewed_text: string;
  review_notes: string | null;
  original_confidence_score: number | null;
  created_by_id: string;
  created_at: string;
}

export interface VerifiedOcrExtract {
  ocr_page_result_id: string;
  case_id: string;
  job_id: string;
  evidence_file_id: string;
  source_filename: string;
  source_relative_path: string;
  source_sha256: string;
  page_number: number;
  output_label: string;
  confidence_score: number | null;
  is_low_confidence: boolean;
  review_status: OcrPageReviewStatus;
  text_source: "ORIGINAL_OCR" | "REVIEWED_VERSION";
  verified_text: string;
  ocr_engine_name: string;
  ocr_engine_version: string;
  language_config: string;
}

export interface ModelStatusResponse {
  status: "READY" | "LOADING" | "UNAVAILABLE" | "DEGRADED";
  model_id: string | null;
  version: string;
  provider_type: string;
  detail: string;
  supports_tool_proposals: boolean;
  supported_languages: string[];
}

export interface RegisteredToolDescriptor {
  tool_id: string;
  name: string;
  version: string;
  description: string;
  required_permission: string;
  requires_case_access: boolean;
  timeout_seconds: number;
  input_schema: Record<string, unknown>;
}

export interface EvidenceCitation {
  citation_id: string;
  case_number: string;
  evidence_filename: string;
  evidence_file_id: string;
  relative_path: string | null;
  row_number: number | null;
  page_number: number | null;
  processing_job_id: string | null;
  source_sha256: string | null;
  is_ocr: boolean;
  ocr_output_label: string | null;
  ocr_confidence_score: number | null;
  ocr_review_status: string | null;
  provenance_verified: boolean;
  unsupported_reason: string | null;
}

export interface Conversation {
  id: string;
  case_id: string;
  created_by_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  case_id: string;
  user_id: string;
  role: "INVESTIGATOR" | "AGENT" | "SYSTEM";
  original_text: string;
  detected_language: string;
  processing_status: "COMPLETED" | "FAILED" | "CANCELLED" | "UNSUPPORTED" | "MODEL_UNAVAILABLE";
  agent_execution_id: string | null;
  response_type: string;
  structured_payload: Record<string, unknown> | null;
  evidence_citations: EvidenceCitation[];
  warnings: string[];
  uncertainty_notes: string | null;
  model_metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ChatSubmitResponse {
  user_message: ChatMessage;
  agent_message: ChatMessage;
  response: Record<string, unknown> | null;
}

export type AnalysisType =
  | "NUMBER_PROFILE"
  | "CONTACT_FREQUENCY"
  | "TIME_ACTIVITY"
  | "IMEI_IMSI"
  | "CELL_TOWERS"
  | "IPDR_ANALYSIS"
  | "BANK_ANALYSIS"
  | "CDR_BANK_CORRELATION"
  | "IPDR_CASE_CORRELATION"
  | "CROSS_CASE_CORRELATION";

export type FindingCategory =
  | "OBSERVED_FACT"
  | "CALCULATED_STATISTIC"
  | "POTENTIAL_INDICATOR"
  | "DATA_INCONSISTENCY"
  | "INSUFFICIENT_DATA";

export interface AnalysisParametersInput {
  target_number?: string | null;
  account_reference?: string | null;
  target_identifier?: string | null;
  date_from?: string | null;
  date_to?: string | null;
  top_n?: number;
  ranking_by?: "call_count" | "duration_seconds";
  night_start_hour?: number;
  night_end_hour?: number;
  gap_hours_threshold?: number;
  window_minutes?: number;
}

export interface AnalysisSourceRef {
  record_id: string;
  record_type: string;
  case_id: string;
  case_number: string | null;
  evidence_file_id: string;
  source_filename: string;
  source_relative_path: string | null;
  row_number: number | null;
  page_number: number | null;
  source_sha256: string | null;
  processing_job_id: string | null;
  timestamp_iso: string | null;
  provenance_verified: boolean;
  unsupported_reason: string | null;
}

export interface AnalysisFinding {
  id: string;
  case_id: string;
  job_id: string;
  analysis_type: string;
  result_key: string;
  algorithm_version: string;
  finding_category: FindingCategory;
  title: string;
  description: string;
  method_description: string;
  parameters: Record<string, unknown>;
  result_payload: Record<string, unknown>;
  limitations: string;
  data_quality_note: string | null;
  source_references: AnalysisSourceRef[];
  input_record_count: number;
  executed_by_id: string;
  executed_at: string;
}

export interface AnalysisJob {
  id: string;
  case_id: string;
  initiated_by_id: string;
  analysis_type: AnalysisType;
  algorithm_version: string;
  status: string;
  parameters: Record<string, unknown>;
  parameters_hash: string;
  progress_pct: number;
  total_input_records: number;
  warnings_count: number;
  cancel_requested: boolean;
  duration_ms: number;
  summary_message: string | null;
  error_detail: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface AnalysisJobDetailResponse {
  job: AnalysisJob;
  findings: AnalysisFinding[];
}

export type GuidancePriority = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";

export type RecommendationStatus = "NEW" | "REVIEWED" | "ACCEPTED" | "DISMISSED" | "COMPLETED";

export type GuidanceQuestionType =
  | "MISSING_INFORMATION"
  | "RECORDS_NEEDING_REVIEW"
  | "NEXT_VERIFICATION_STEPS"
  | "RECORD_INCONSISTENCIES"
  | "UNPROCESSED_FILES"
  | "UNVERIFIED_OBSERVATIONS";

export interface CaseCompleteness {
  case_id: string;
  available_categories: string[];
  missing_categories: string[];
  total_inventoried_files: number;
  unprocessed_files_count: number;
  files_needing_ocr_count: number;
  integrity_warnings_count: number;
  cdr_count: number;
  ipdr_count: number;
  caf_count: number;
  bank_count: number;
  rejected_records_count: number;
  unconfirmed_mappings_count: number;
  ocr_total_pages: number;
  ocr_low_confidence_pages: number;
  ocr_unreviewed_pages: number;
  completed_analysis_jobs: number;
  data_quality_warnings: string[];
  assessment_criteria: string[];
  limitations: string;
}

export interface EvidenceGap {
  id: string;
  case_id: string;
  gap_code: string;
  rule_id: string;
  rule_version: string;
  title: string;
  description: string;
  detection_reason: string;
  severity: GuidancePriority;
  recommended_action: string;
  limitations: string;
  source_references: AnalysisSourceRef[];
  detected_at: string;
}

export interface DataQualityIssue {
  id: string;
  case_id: string;
  issue_key: string;
  issue_type: string;
  severity: GuidancePriority;
  title: string;
  description: string;
  conflicting_sources: Array<Record<string, unknown>>;
  limitations: string;
  is_reviewed: boolean;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  detected_at: string;
}

export interface GuidanceRecommendation {
  id: string;
  case_id: string;
  recommendation_key: string;
  rule_id: string;
  rule_version: string;
  title: string;
  description: string;
  triggering_observation: string;
  reason: string;
  source_references: AnalysisSourceRef[];
  suggested_steps: string[];
  priority: GuidancePriority;
  priority_reason: string;
  limitations: string;
  status: RecommendationStatus;
  created_at: string;
  updated_at: string;
}

export interface RecommendationHistoryEntry {
  id: string;
  recommendation_id: string;
  actor_id: string;
  event_kind: string;
  previous_status: string | null;
  new_status: string | null;
  previous_priority: string | null;
  new_priority: string | null;
  explanation: string | null;
  created_at: string;
}

export interface RecommendationDetailResponse {
  recommendation: GuidanceRecommendation;
  history: RecommendationHistoryEntry[];
}

export interface GuidanceOverviewResponse {
  completeness: CaseCompleteness;
  gaps: EvidenceGap[];
  data_quality_issues: DataQualityIssue[];
  recommendations: GuidanceRecommendation[];
}

export interface GuidanceQuestionResponse {
  supported: boolean;
  question_key: string | null;
  headline: string;
  answer_points: string[];
  related_items: Array<Record<string, unknown>>;
  limitations: string;
}

export interface LegalSearchResult {
  provision_id: string;
  version_id: string;
  act_code: string;
  act_name: string;
  short_name: string;
  section_number: string;
  heading: string;
  topic_tags: string[];
  statutory_text: string | null;
  is_verbatim_text: boolean;
  summary_text: string;
  version_identifier: string;
  effective_from: string | null;
  effective_to: string | null;
  repealed_or_superseded: boolean;
  amendment_note: string | null;
  verification_status: string;
  verified_at: string;
  official_source_name: string;
  official_source_url: string;
  package_status: string;
}

export interface LegalVersionDTO {
  id: string;
  version_identifier: string;
  statutory_text: string | null;
  is_verbatim_text: boolean;
  summary_text: string;
  effective_from: string | null;
  effective_to: string | null;
  amendment_note: string | null;
  verification_status: string;
  verified_at: string;
  official_source_url: string;
  is_current: boolean;
}

export interface LegalProvisionDetailResponse {
  provision_id: string;
  act_code: string;
  act_name: string;
  short_name: string;
  section_number: string;
  heading: string;
  topic_tags: string[];
  repealed_or_superseded: boolean;
  official_authority_name: string;
  selected_version: LegalVersionDTO;
  all_versions: LegalVersionDTO[];
  amendments: Array<{
    id: string;
    amending_act_or_gazette: string;
    effective_date: string | null;
    change_summary: string;
    recorded_at: string;
  }>;
  applicability: {
    can_determine: boolean;
    applicable_on_incident_date: boolean | null;
    status_label: string;
    requires_legal_cell_review: boolean;
    explanation: string;
    missing_information: string[];
  };
  disclaimer: string;
}

export interface LegalPackageStatus {
  id: string;
  package_version: string;
  title: string;
  created_at_package: string;
  source_verified_at: string;
  installed_at: string;
  manifest_sha256: string;
  signature_status: string;
  status: string;
  is_outdated: boolean;
  provisions_count: number;
}

export interface CaseLegalReference {
  id: string;
  case_id: string;
  provision_id: string;
  provision_version_id: string;
  requires_legal_cell_review: boolean;
  marked_for_review: boolean;
  review_notes: string | null;
  created_at: string;
  advisory: Record<string, unknown>;
}

export type DocumentType = "REPORT" | "OFFICIAL_LETTER" | "EMAIL_DRAFT";
export type DocumentFormat = "PDF" | "DOCX" | "TXT";

export interface DocumentTemplate {
  id: string;
  template_code: string;
  document_type: DocumentType;
  language: "en" | "ta";
  version: string;
  name: string;
  description: string;
  required_fields: string[];
  allowed_formats: DocumentFormat[];
}

export interface GeneratedDocument {
  id: string;
  case_id: string;
  document_type: DocumentType;
  format: DocumentFormat;
  language: "en" | "ta";
  version_number: number;
  parent_document_id: string | null;
  is_superseded: boolean;
  status: "PREVIEW" | "FINALIZED" | "FAILED" | "INVALIDATED";
  template_code: string;
  template_version: string;
  title: string;
  output_filename: string;
  file_sha256: string | null;
  file_size_bytes: number;
  source_fingerprint_sha256: string;
  rendered_preview: Record<string, unknown>;
  sensitive_identifiers_confirmed: boolean;
  created_by_id: string;
  finalized_by_id: string | null;
  created_at: string;
  finalized_at: string | null;
  error_detail: string | null;
}

export interface GeneratedDocumentDetailResponse {
  document: GeneratedDocument;
  events: Array<{
    id: string;
    actor_id: string;
    event_type: string;
    detail: string | null;
    occurred_at: string;
  }>;
}
