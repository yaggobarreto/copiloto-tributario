"""Relatórios PDF (SPEC §14, §16) e download por link assinado."""

import uuid

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from app.config import get_settings
from app.core.deps import TenantDep
from app.core.errors import AppError, not_found
from app.core.pagination import clamp_limit
from app.db.models import Company, Report
from app.modules import audit
from app.modules.reports import service
from app.modules.reports.schemas import ReportCreate, ReportOut
from app.storage import StorageError, get_storage, verify_download

router = APIRouter(tags=["reports"])
CONTENT_TYPES = {".pdf": "application/pdf", ".xml": "application/xml"}


@router.post("/companies/{company_id}/reports", status_code=202, response_model=ReportOut)
def create_report(company_id: uuid.UUID, body: ReportCreate, t: TenantDep) -> ReportOut:
    company = t.company(company_id)
    try:
        report = service.create_report(
            t.db, company, simulation_id=body.simulation_id, user_id=t.user.id, ip=t.ip
        )
    except service.ReportError as exc:
        raise AppError(409, "report_unavailable", str(exc).capitalize() + ".") from exc
    out = ReportOut.model_validate(report)
    t.db.commit()
    service.enqueue_report(report, company.firm_id)
    return out


@router.get("/companies/{company_id}/reports", response_model=list[ReportOut])
def list_reports(company_id: uuid.UUID, t: TenantDep, limit: int = 20) -> list[Report]:
    t.company(company_id)
    return list(
        t.db.scalars(
            select(Report)
            .where(Report.company_id == company_id)
            .order_by(Report.created_at.desc())
            .limit(clamp_limit(limit))
        )
    )


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, t: TenantDep) -> ReportOut:
    """Status do relatório. Quando pronto, traz uma URL assinada de curta duração."""
    report = t.db.get(Report, report_id)
    if report is None or not t.ctx.can_access_company(report.company_id):
        raise not_found("relatório")
    out = ReportOut.model_validate(report)
    if report.status == "ready":
        company = t.db.get(Company, report.company_id)
        if company is None:
            raise not_found("empresa")
        out.filename = service.filename_for(company, report.created_at)
        out.download_url = get_storage().signed_url(
            report.storage_key, get_settings().report_url_ttl_seconds, out.filename
        )
        audit.record(
            t.db,
            "report.download",
            actor_user_id=t.user.id,
            firm_id=company.firm_id,
            company_id=company.id,
            target_type="report",
            target_id=report.id,
            ip=t.ip,
        )
    return out


@router.get("/files/{token}", include_in_schema=False)
def download_file(token: str) -> Response:
    """Entrega um arquivo do storage local a partir de um link assinado (sem login)."""
    try:
        key, filename = verify_download(token)
        data = get_storage().get(key)
    except StorageError as exc:
        raise AppError(404, "file_unavailable", "Link inválido ou expirado.") from exc
    suffix = "." + key.rsplit(".", 1)[-1] if "." in key else ""
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if filename:
        safe = "".join(c for c in filename if c.isalnum() or c in "-_.") or "arquivo"
        headers["Content-Disposition"] = f'attachment; filename="{safe}"'
    return Response(
        content=data,
        media_type=CONTENT_TYPES.get(suffix, "application/octet-stream"),
        headers=headers,
    )
