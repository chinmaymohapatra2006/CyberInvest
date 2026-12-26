"""Deterministic Analysis Job Manager & Orchestration Service.

Coordinates authorization, case isolation, provenance enforcement, idempotent retries,
cancellation, restart recovery, and audit logging without leaking sensitive evidence text.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analysis.algorithms import (
    analyze_bank_transactions,
    analyze_cell_towers,
    analyze_contact_frequency,
    analyze_imei_imsi,
    analyze_ipdr,
    analyze_number_profile,
    analyze_time_activity,
    correlate_cdr_and_bank,
    correlate_cross_case_authorized,
    correlate_ipdr_with_case,
)
from app.analysis.contracts import (
    ALGORITHM_VERSIONS,
    AnalysisExecutionOutcome,
    AnalysisFinding,
    AnalysisType,
)
from app.analysis.data_access import AnalysisDataRetriever
from app.analysis.validation import AnalysisValidator
from app.audit import AuditEventInput, AuditService
from app.cases.authorization import CaseAuthorizationService
from app.database.analysis_models import AnalysisJobModel, AnalysisResultModel
from app.exceptions import ConflictAppError, NotFoundAppError, ValidationAppError
from app.schemas.analysis import (
    AnalysisFindingDTO,
    AnalysisJobDetailResponse,
    AnalysisJobDTO,
    AnalysisParametersInput,
    AnalysisSourceRefDTO,
)
from app.security import ActorContext, AuthorizationService, Permission

logger = logging.getLogger("cyberinvest.analysis")

TERMINAL_JOB_STATUSES = frozenset({"COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED"})


def _canonical_params_json(params: AnalysisParametersInput) -> tuple[str, str]:
    raw_dict = params.model_dump(mode="json")
    canonical = json.dumps(raw_dict, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return canonical, digest


class AnalysisJobManager:
    """Manages deterministic investigation analysis jobs and persists provenanced results."""

    def __init__(
        self,
        *,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)

    def _authorize_analysis(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        analysis_type: AnalysisType,
    ):
        self._authz.authorize(session, actor, Permission.INVESTIGATION_ANALYSIS)
        if analysis_type == AnalysisType.CROSS_CASE_CORRELATION:
            self._authz.authorize(session, actor, Permission.CROSS_CASE_CORRELATION)
        return self._case_authz.authorize_case_access(session, actor, case_id)

    def create_and_run_job(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        analysis_type_str: str,
        params: AnalysisParametersInput,
    ) -> AnalysisJobDetailResponse:
        """Authorize, validate inputs, persist AnalysisJobModel, and execute."""
        try:
            analysis_type = AnalysisType(analysis_type_str)
        except ValueError:
            raise ValidationAppError(
                f"Unsupported analysis_type '{analysis_type_str}'."
            ) from None

        case_row = self._authorize_analysis(session, actor, case_id, analysis_type)
        AnalysisValidator.validate_date_range(params.date_from, params.date_to)
        if analysis_type == AnalysisType.NUMBER_PROFILE:
            AnalysisValidator.validate_required_phone(params.target_number)

        canonical_json, params_hash = _canonical_params_json(params)
        algo_ver = ALGORITHM_VERSIONS.get(analysis_type.value, "1.0.0")
        now = datetime.now(UTC)
        job_id = str(uuid.uuid4())

        job = AnalysisJobModel(
            id=job_id,
            case_id=case_row.id,
            initiated_by_id=actor.user_id,
            analysis_type=analysis_type.value,
            algorithm_version=algo_ver,
            status="QUEUED",
            parameters_json=canonical_json,
            parameters_hash=params_hash,
            progress_pct=0,
            total_input_records=0,
            warnings_count=0,
            cancel_requested=False,
            duration_ms=0,
            created_at=now,
        )
        session.add(job)
        self._audit.record(
            session,
            AuditEventInput(
                event_type="ANALYSIS_JOB_STARTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "job_id": job_id,
                    "analysis_type": analysis_type.value,
                    "algorithm_version": algo_ver,
                },
            ),
        )
        session.commit()

        return self._execute_job(session, actor, job, case_row.crime_number, params)

    def _execute_job(
        self,
        session: Session,
        actor: ActorContext,
        job: AnalysisJobModel,
        case_number: str,
        params: AnalysisParametersInput,
    ) -> AnalysisJobDetailResponse:
        t0 = time.perf_counter()
        job.status = "RUNNING"
        job.started_at = datetime.now(UTC)
        job.progress_pct = 15
        session.commit()

        analysis_type = AnalysisType(job.analysis_type)
        try:
            # Refresh cancel flag before heavy computation.
            session.refresh(job)
            if job.cancel_requested:
                return self._finalize_cancelled(session, actor, job, t0)

            outcome = self._dispatch_algorithm(
                session=session,
                actor=actor,
                case_id=job.case_id,
                case_number=case_number,
                analysis_type=analysis_type,
                params=params,
            )

            session.refresh(job)
            if job.cancel_requested:
                return self._finalize_cancelled(session, actor, job, t0)

            validated_findings = AnalysisValidator.validate_findings(outcome.findings)

            changed_files = AnalysisDataRetriever.count_changed_evidence_files(
                session, job.case_id
            )
            rejected_counts = AnalysisDataRetriever.count_rejected_records_for_case(
                session, job.case_id
            )
            all_warnings = list(outcome.warnings)
            if changed_files:
                all_warnings.append(
                    f"Integrity warning: {changed_files} file(s) in case have CHANGED baseline."
                )
            if rejected_counts:
                desc = ", ".join(f"{k}={v}" for k, v in sorted(rejected_counts.items()))
                all_warnings.append(
                    f"Omitted invalid/rejected source rows from numeric metrics: {desc}."
                )

            # Idempotency guard: remove stale partial rows for same job_id before inserting.
            session.execute(
                delete(AnalysisResultModel).where(AnalysisResultModel.job_id == job.id)
            )

            now = datetime.now(UTC)
            stored_rows: list[AnalysisResultModel] = []
            for finding in validated_findings:
                model_row = self._to_result_model(
                    job=job,
                    actor_id=actor.user_id,
                    finding=finding,
                    executed_at=now,
                )
                session.add(model_row)
                stored_rows.append(model_row)

            duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
            job.total_input_records = outcome.total_input_records
            job.warnings_count = len(all_warnings)
            job.progress_pct = 100
            job.duration_ms = duration_ms
            job.completed_at = now
            job.status = "COMPLETED_WITH_WARNINGS" if all_warnings else "COMPLETED"
            job.summary_message = (
                validated_findings[0].description[:500]
                if validated_findings
                else "Analysis completed."
            )

            audit_evt = (
                "CROSS_CASE_CORRELATION_EXECUTED"
                if analysis_type == AnalysisType.CROSS_CASE_CORRELATION
                else "ANALYSIS_JOB_COMPLETED"
            )
            self._audit.record(
                session,
                AuditEventInput(
                    event_type=audit_evt,
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": job.case_id,
                        "job_id": job.id,
                        "analysis_type": job.analysis_type,
                        "status": job.status,
                        "total_input_records": job.total_input_records,
                        "findings_count": len(stored_rows),
                        "duration_ms": duration_ms,
                    },
                ),
            )
            session.commit()
            logger.info(
                "Deterministic analysis job completed",
                extra={
                    "context": {
                        "job_id": job.id,
                        "case_id": job.case_id,
                        "analysis_type": job.analysis_type,
                        "findings_count": len(stored_rows),
                    }
                },
            )
            return AnalysisJobDetailResponse(
                job=self._job_to_dto(job),
                findings=[self._result_to_dto(r) for r in stored_rows],
            )
        except Exception as exc:
            session.rollback()
            duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
            failed_job = session.get(AnalysisJobModel, job.id)
            if failed_job is not None:
                failed_job.status = "FAILED"
                failed_job.duration_ms = duration_ms
                failed_job.completed_at = datetime.now(UTC)
                failed_job.error_detail = str(exc)[:500]
                self._audit.record(
                    session,
                    AuditEventInput(
                        event_type="ANALYSIS_JOB_FAILED",
                        result="FAILURE",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={
                            "case_id": job.case_id,
                            "job_id": job.id,
                            "analysis_type": job.analysis_type,
                        },
                    ),
                )
                session.commit()
            raise

    def _finalize_cancelled(
        self,
        session: Session,
        actor: ActorContext,
        job: AnalysisJobModel,
        t0: float,
    ) -> AnalysisJobDetailResponse:
        session.execute(delete(AnalysisResultModel).where(AnalysisResultModel.job_id == job.id))
        job.status = "CANCELLED"
        job.completed_at = datetime.now(UTC)
        job.duration_ms = max(1, int((time.perf_counter() - t0) * 1000))
        job.summary_message = "Analysis job cancelled prior to result persistence."
        self._audit.record(
            session,
            AuditEventInput(
                event_type="ANALYSIS_JOB_CANCELLED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": job.case_id, "job_id": job.id},
            ),
        )
        session.commit()
        return AnalysisJobDetailResponse(job=self._job_to_dto(job), findings=[])

    def _dispatch_algorithm(
        self,
        *,
        session: Session,
        actor: ActorContext,
        case_id: str,
        case_number: str,
        analysis_type: AnalysisType,
        params: AnalysisParametersInput,
    ) -> AnalysisExecutionOutcome:
        algo_ver = ALGORITHM_VERSIONS.get(analysis_type.value, "1.0.0")

        if analysis_type == AnalysisType.NUMBER_PROFILE:
            target = params.target_number or ""
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=target,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            cafs = AnalysisDataRetriever.fetch_caf_rows(session, case_id, target_number=target)
            findings, warns = analyze_number_profile(
                cdrs,
                cafs,
                target_number=target,
                case_number=case_number,
                date_from=params.date_from,
                date_to=params.date_to,
                top_n=params.top_n,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs) + len(cafs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.CONTACT_FREQUENCY:
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=params.target_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = analyze_contact_frequency(
                cdrs,
                target_number=params.target_number,
                case_number=case_number,
                ranking_by=params.ranking_by,
                date_from=params.date_from,
                date_to=params.date_to,
                top_n=params.top_n,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.TIME_ACTIVITY:
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=params.target_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = analyze_time_activity(
                cdrs,
                case_number=case_number,
                night_start_hour=params.night_start_hour,
                night_end_hour=params.night_end_hour,
                spike_multiplier=params.spike_multiplier,
                gap_hours_threshold=params.gap_hours_threshold,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.IMEI_IMSI:
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=params.target_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            cafs = AnalysisDataRetriever.fetch_caf_rows(
                session, case_id, target_number=params.target_number
            )
            findings, warns = analyze_imei_imsi(cdrs, cafs, case_number=case_number)
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs) + len(cafs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.CELL_TOWERS:
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=params.target_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = analyze_cell_towers(
                cdrs,
                case_number=case_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.IPDR_ANALYSIS:
            ipdrs = AnalysisDataRetriever.fetch_ipdr_rows(
                session,
                case_id,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = analyze_ipdr(
                ipdrs,
                case_number=case_number,
                date_from=params.date_from,
                date_to=params.date_to,
                top_n=params.top_n,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(ipdrs),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.BANK_ANALYSIS:
            txns = AnalysisDataRetriever.fetch_bank_rows(
                session,
                case_id,
                account_reference=params.account_reference,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = analyze_bank_transactions(
                txns,
                case_number=case_number,
                account_reference=params.account_reference,
                rapid_window_days=params.rapid_window_days,
                round_amount_multiple=params.round_amount_multiple,
                burst_min_count=params.burst_min_count,
                volume_spike_multiplier=params.volume_spike_multiplier,
                date_from=params.date_from,
                date_to=params.date_to,
                top_n=params.top_n,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(txns),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.CDR_BANK_CORRELATION:
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session,
                case_id,
                target_number=params.target_number,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            txns = AnalysisDataRetriever.fetch_bank_rows(
                session,
                case_id,
                account_reference=params.account_reference,
                date_from=params.date_from,
                date_to=params.date_to,
            )
            findings, warns = correlate_cdr_and_bank(
                cdrs,
                txns,
                case_number=case_number,
                window_minutes=params.window_minutes,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(cdrs) + len(txns),
                findings=findings,
                warnings=warns,
            )

        if analysis_type == AnalysisType.IPDR_CASE_CORRELATION:
            ipdrs = AnalysisDataRetriever.fetch_ipdr_rows(
                session, case_id, date_from=params.date_from, date_to=params.date_to
            )
            cdrs = AnalysisDataRetriever.fetch_cdr_rows(
                session, case_id, date_from=params.date_from, date_to=params.date_to
            )
            cafs = AnalysisDataRetriever.fetch_caf_rows(session, case_id)
            txns = AnalysisDataRetriever.fetch_bank_rows(
                session, case_id, date_from=params.date_from, date_to=params.date_to
            )
            findings, warns = correlate_ipdr_with_case(
                ipdrs,
                cdrs,
                cafs,
                txns,
                case_number=case_number,
                window_minutes=params.window_minutes,
            )
            return AnalysisExecutionOutcome(
                analysis_type=analysis_type,
                algorithm_version=algo_ver,
                total_input_records=len(ipdrs) + len(cdrs) + len(cafs) + len(txns),
                findings=findings,
                warnings=warns,
            )

        # CROSS_CASE_CORRELATION: strictly limited to caller's actively assigned cases.
        authorized_cases = AnalysisDataRetriever.list_authorized_cases_for_io(session, actor)
        cross_data = AnalysisDataRetriever.fetch_cross_case_identifiers(session, authorized_cases)
        total_scanned = sum(len(v) for v in cross_data.values())
        findings, warns = correlate_cross_case_authorized(
            authorized_cases,
            cross_data,
            anchor_case_id=case_id,
            target_identifier=params.target_identifier,
        )
        return AnalysisExecutionOutcome(
            analysis_type=analysis_type,
            algorithm_version=algo_ver,
            total_input_records=total_scanned,
            findings=findings,
            warnings=warns,
        )

    def list_jobs(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        *,
        limit: int = 50,
    ) -> list[AnalysisJobDTO]:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_ANALYSIS)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        rows = (
            session.execute(
                select(AnalysisJobModel)
                .where(AnalysisJobModel.case_id == case_row.id)
                .order_by(AnalysisJobModel.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._job_to_dto(j) for j in rows]

    def get_job_detail(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        job_id: str,
    ) -> AnalysisJobDetailResponse:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_ANALYSIS)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        job = session.execute(
            select(AnalysisJobModel).where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if job is None:
            raise NotFoundAppError(
                error_code="ANALYSIS_JOB_NOT_FOUND",
                message="Authorized analysis job was not found.",
            )
        findings = (
            session.execute(
                select(AnalysisResultModel)
                .where(
                    AnalysisResultModel.job_id == job.id,
                    AnalysisResultModel.case_id == case_row.id,
                )
                .order_by(AnalysisResultModel.id.asc())
            )
            .scalars()
            .all()
        )
        return AnalysisJobDetailResponse(
            job=self._job_to_dto(job),
            findings=[self._result_to_dto(r) for r in findings],
        )

    def cancel_job(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        job_id: str,
    ) -> AnalysisJobDTO:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_ANALYSIS)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        job = session.execute(
            select(AnalysisJobModel).where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if job is None:
            raise NotFoundAppError(
                error_code="ANALYSIS_JOB_NOT_FOUND",
                message="Authorized analysis job was not found.",
            )
        if job.status in TERMINAL_JOB_STATUSES:
            raise ConflictAppError(
                error_code="ANALYSIS_JOB_ALREADY_TERMINAL",
                message=f"Job is already in terminal state '{job.status}'.",
            )
        job.cancel_requested = True
        if job.status == "QUEUED":
            job.status = "CANCELLED"
            job.completed_at = datetime.now(UTC)
            job.summary_message = "Queued analysis job cancelled by officer."
        self._audit.record(
            session,
            AuditEventInput(
                event_type="ANALYSIS_JOB_CANCELLED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "job_id": job.id},
            ),
        )
        session.commit()
        return self._job_to_dto(job)

    def retry_job(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        job_id: str,
    ) -> AnalysisJobDetailResponse:
        """Safely retry FAILED/CANCELLED jobs or return completed job idempotently."""
        detail = self.get_job_detail(session, actor, case_id, job_id)
        if detail.job.status in {"COMPLETED", "COMPLETED_WITH_WARNINGS"}:
            return detail

        job = session.execute(
            select(AnalysisJobModel).where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.case_id == detail.job.case_id,
            )
        ).scalar_one()
        if job.status in {"QUEUED", "RUNNING"}:
            raise ConflictAppError(
                error_code="ANALYSIS_JOB_ACTIVE",
                message="Job is currently active and cannot be retried.",
            )

        analysis_type = AnalysisType(job.analysis_type)
        case_row = self._authorize_analysis(session, actor, case_id, analysis_type)
        params = AnalysisParametersInput.model_validate_json(job.parameters_json)
        job.cancel_requested = False
        job.error_detail = None
        job.progress_pct = 0
        session.commit()
        return self._execute_job(session, actor, job, case_row.crime_number, params)

    @staticmethod
    def recover_interrupted_jobs(session: Session) -> int:
        """Mark interrupted RUNNING/QUEUED jobs on unexpected restart as FAILED cleanly."""
        interrupted = (
            session.execute(
                select(AnalysisJobModel).where(
                    AnalysisJobModel.status.in_(["QUEUED", "RUNNING"])
                )
            )
            .scalars()
            .all()
        )
        now = datetime.now(UTC)
        for job in interrupted:
            job.status = "FAILED"
            job.completed_at = now
            job.error_detail = "Interrupted by application shutdown or restart before completion."
        if interrupted:
            session.commit()
        return len(interrupted)

    @staticmethod
    def _to_result_model(
        *,
        job: AnalysisJobModel,
        actor_id: str,
        finding: AnalysisFinding,
        executed_at: datetime,
    ) -> AnalysisResultModel:
        return AnalysisResultModel(
            id=str(uuid.uuid4()),
            case_id=job.case_id,
            job_id=job.id,
            analysis_type=job.analysis_type,
            result_key=finding.result_key,
            algorithm_version=job.algorithm_version,
            finding_category=finding.finding_category.value,
            title=finding.title[:200],
            description=finding.description,
            method_description=finding.method_description,
            parameters_json=json.dumps(finding.parameters, sort_keys=True, default=str),
            result_payload_json=json.dumps(finding.result_payload, sort_keys=True, default=str),
            limitations=finding.limitations,
            data_quality_note=(
                finding.data_quality_note[:512] if finding.data_quality_note else None
            ),
            source_references_json=json.dumps(
                [r.to_dict() for r in finding.source_references], default=str
            ),
            input_record_ids_json=json.dumps(finding.input_record_ids),
            executed_by_id=actor_id,
            executed_at=executed_at,
        )

    @staticmethod
    def _job_to_dto(job: AnalysisJobModel) -> AnalysisJobDTO:
        return AnalysisJobDTO(
            id=job.id,
            case_id=job.case_id,
            initiated_by_id=job.initiated_by_id,
            analysis_type=job.analysis_type,
            algorithm_version=job.algorithm_version,
            status=job.status,
            parameters=json.loads(job.parameters_json or "{}"),
            parameters_hash=job.parameters_hash,
            progress_pct=job.progress_pct,
            total_input_records=job.total_input_records,
            warnings_count=job.warnings_count,
            cancel_requested=job.cancel_requested,
            duration_ms=job.duration_ms,
            summary_message=job.summary_message,
            error_detail=job.error_detail,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
        )

    @staticmethod
    def _result_to_dto(row: AnalysisResultModel) -> AnalysisFindingDTO:
        refs_raw = json.loads(row.source_references_json or "[]")
        ids_raw = json.loads(row.input_record_ids_json or "[]")
        return AnalysisFindingDTO(
            id=row.id,
            case_id=row.case_id,
            job_id=row.job_id,
            analysis_type=row.analysis_type,
            result_key=row.result_key,
            algorithm_version=row.algorithm_version,
            finding_category=row.finding_category,
            title=row.title,
            description=row.description,
            method_description=row.method_description,
            parameters=json.loads(row.parameters_json or "{}"),
            result_payload=json.loads(row.result_payload_json or "{}"),
            limitations=row.limitations,
            data_quality_note=row.data_quality_note,
            source_references=[AnalysisSourceRefDTO.model_validate(r) for r in refs_raw],
            input_record_count=len(ids_raw),
            executed_by_id=row.executed_by_id,
            executed_at=row.executed_at,
        )
