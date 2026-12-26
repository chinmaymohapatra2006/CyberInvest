"""API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.admin_accounts import router as admin_accounts_router
from app.api.v1.admin_audit import router as admin_audit_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.chat import router as chat_router
from app.api.v1.documents import router as documents_router
from app.api.v1.evidence import router as evidence_router
from app.api.v1.guidance import router as guidance_router
from app.api.v1.health import router as health_router
from app.api.v1.io_workspace import router as io_workspace_router
from app.api.v1.legal import router as legal_router
from app.api.v1.ocr import router as ocr_router
from app.api.v1.parsing import router as parsing_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(admin_accounts_router)
api_v1_router.include_router(admin_audit_router)
api_v1_router.include_router(io_workspace_router)
api_v1_router.include_router(cases_router)
api_v1_router.include_router(evidence_router)
api_v1_router.include_router(parsing_router)
api_v1_router.include_router(ocr_router)
api_v1_router.include_router(chat_router)
api_v1_router.include_router(analysis_router)
api_v1_router.include_router(guidance_router)
api_v1_router.include_router(legal_router)
api_v1_router.include_router(documents_router)
