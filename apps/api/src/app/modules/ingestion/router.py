"""Upload de XML/ZIP, status do lote e consulta de notas (SPEC §14)."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, File, Query, UploadFile
from sqlalchemy import and_, func, or_, select

from app.config import get_settings
from app.core.deps import TenantDep
from app.core.errors import AppError, not_found
from app.core.pagination import Page, clamp_limit, decode_cursor, encode_cursor
from app.db.models import FiscalDocument, IngestionBatch, ValidationIssue
from app.modules import audit
from app.modules.ingestion.safe_io import (
    ZIP_MAGIC,
    ExtractedFile,
    UnsafeInputError,
    extract_zip,
    looks_like_xml,
)
from app.modules.ingestion.schemas import BatchOut, DocumentListItem, DocumentOut, IssueOut
from app.modules.ingestion.service import create_batch
from app.workers.queue import enqueue

router = APIRouter(tags=["ingestion"])
MB = 1024 * 1024


def _read_files(upload: UploadFile) -> list[ExtractedFile]:
    settings = get_settings()
    limit = settings.max_upload_mb * MB
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise AppError(413, "file_too_large", f"arquivo maior que {settings.max_upload_mb} MB")
    if not data:
        raise AppError(422, "empty_file", "arquivo vazio")
    name = upload.filename or "upload"
    try:
        if data.startswith(ZIP_MAGIC):
            return extract_zip(
                data,
                max_files=settings.max_zip_files,
                max_uncompressed_bytes=settings.max_zip_uncompressed_mb * MB,
            )
    except UnsafeInputError as exc:
        raise AppError(422, exc.code, exc.message) from exc
    if looks_like_xml(data):
        return [ExtractedFile(name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1], data)]
    raise AppError(415, "unsupported_file", "envie um arquivo .xml ou .zip")


@router.post("/companies/{company_id}/documents/upload", response_model=BatchOut, status_code=202)
def upload_documents(
    company_id: uuid.UUID, file: Annotated[UploadFile, File()], t: TenantDep
) -> IngestionBatch:
    company = t.company(company_id)
    t.require_company_staff(company)
    files = _read_files(file)
    batch = create_batch(
        t.db, company, files, original_filename=file.filename or "upload", user_id=t.user.id
    )
    audit.record(
        t.db,
        "ingestion.upload",
        actor_user_id=t.user.id,
        firm_id=company.firm_id,
        company_id=company.id,
        target_type="ingestion_batch",
        target_id=batch.id,
        metadata={"files": len(files), "filename": batch.original_filename},
        ip=t.ip,
    )
    t.db.commit()  # o worker lê o lote em outra transação
    enqueue("ingest_batch", batch_id=str(batch.id), company_id=str(company.id))
    return batch


@router.get("/ingestion/batches/{batch_id}", response_model=BatchOut)
def get_batch(batch_id: uuid.UUID, t: TenantDep) -> IngestionBatch:
    batch = t.db.get(IngestionBatch, batch_id)
    if batch is None or not t.ctx.can_access_company(batch.company_id):
        raise not_found("lote")
    return batch


@router.get("/companies/{company_id}/batches", response_model=list[BatchOut])
def list_batches(
    company_id: uuid.UUID, t: TenantDep, limit: Annotated[int, Query()] = 20
) -> list[IngestionBatch]:
    t.company(company_id)
    return list(
        t.db.scalars(
            select(IngestionBatch)
            .where(IngestionBatch.company_id == company_id)
            .order_by(IngestionBatch.created_at.desc())
            .limit(clamp_limit(limit))
        )
    )


def _open_issue_counts(t: TenantDep, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = t.db.execute(
        select(ValidationIssue.document_id, func.count())
        .where(ValidationIssue.document_id.in_(ids), ValidationIssue.status == "open")
        .group_by(ValidationIssue.document_id)
    ).all()
    return {doc_id: int(n) for doc_id, n in rows if doc_id is not None}


@router.get("/companies/{company_id}/documents", response_model=Page[DocumentListItem])
def list_documents(
    company_id: uuid.UUID,
    t: TenantDep,
    period_start: date | None = None,
    period_end: date | None = None,
    direction: Literal["inbound", "outbound"] | None = None,
    doc_type: Literal["nfe", "nfce", "nfse"] | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    with_issues: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[DocumentListItem]:
    t.company(company_id)
    limit = clamp_limit(limit)
    stmt = select(FiscalDocument).where(FiscalDocument.company_id == company_id)
    if period_start:
        stmt = stmt.where(FiscalDocument.issue_date >= period_start)
    if period_end:
        stmt = stmt.where(FiscalDocument.issue_date <= period_end)
    if direction:
        stmt = stmt.where(FiscalDocument.direction == direction)
    if doc_type:
        stmt = stmt.where(FiscalDocument.doc_type == doc_type)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                FiscalDocument.access_key.ilike(like),
                FiscalDocument.issuer_name.ilike(like),
                FiscalDocument.recipient_name.ilike(like),
                FiscalDocument.issuer_cnpj.ilike(like),
            )
        )
    if with_issues:
        stmt = stmt.where(
            select(ValidationIssue.id)
            .where(
                ValidationIssue.document_id == FiscalDocument.id,
                ValidationIssue.status == "open",
            )
            .exists()
        )
    after = decode_cursor(cursor)
    if after:
        try:
            last_date, last_id = date.fromisoformat(after[0]), uuid.UUID(after[1])
        except (ValueError, IndexError, TypeError) as exc:
            raise AppError(400, "invalid_cursor", "cursor inválido") from exc
        stmt = stmt.where(
            or_(
                FiscalDocument.issue_date < last_date,
                and_(FiscalDocument.issue_date == last_date, FiscalDocument.id < last_id),
            )
        )
    rows = list(
        t.db.scalars(
            stmt.order_by(FiscalDocument.issue_date.desc(), FiscalDocument.id.desc()).limit(
                limit + 1
            )
        )
    )
    page, more = rows[:limit], len(rows) > limit
    counts = _open_issue_counts(t, [d.id for d in page])
    items = [
        DocumentListItem.model_validate(d).model_copy(update={"open_issues": counts.get(d.id, 0)})
        for d in page
    ]
    next_cursor = encode_cursor([page[-1].issue_date, page[-1].id]) if more and page else None
    return Page[DocumentListItem](items=items, next_cursor=next_cursor)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, t: TenantDep) -> DocumentOut:
    doc = t.db.get(FiscalDocument, document_id)
    if doc is None or not t.ctx.can_access_company(doc.company_id):
        raise not_found("nota")
    issues = t.db.scalars(
        select(ValidationIssue)
        .where(ValidationIssue.document_id == doc.id)
        .order_by(ValidationIssue.code)
    ).all()
    out = DocumentOut.model_validate(doc)
    out.issues = [IssueOut.model_validate(i) for i in issues]
    out.open_issues = sum(1 for i in issues if i.status == "open")
    return out
