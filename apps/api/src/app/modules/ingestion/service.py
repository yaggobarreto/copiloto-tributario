"""Lotes de importação: gravação dos arquivos brutos, fila e processamento (SPEC §9.1).

O processamento roda no worker com escopo explícito da empresa (RLS ativo). Cada arquivo é
processado em sua própria transação: documento, itens, inconsistências e contadores do lote são
gravados juntos ou não são gravados.
"""

import json
import statistics
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models import Company, FiscalDocument, FiscalDocumentItem, IngestionBatch
from app.db.models import ValidationIssue as Issue
from app.db.session import scoped_session
from app.modules.ingestion.mappings import ParsedDocument, parse_document
from app.modules.ingestion.safe_io import ExtractedFile, UnsafeInputError, parse_xml
from app.modules.rules import get_engine
from app.modules.validation import catalog
from app.storage import StorageError, get_storage
from app.workers.queue import task
from tax_engine import Engine, TaxEngineError

log = get_logger("ingestion")
MAX_BATCH_ERRORS = 200


# ----- criação do lote (API) -----------------------------------------------------


def create_batch(
    db: Session,
    company: Company,
    files: Sequence[ExtractedFile],
    *,
    original_filename: str,
    user_id: uuid.UUID,
) -> IngestionBatch:
    storage = get_storage()
    now = datetime.now(UTC)
    batch_id = uuid.uuid4()
    keys: list[str] = []
    names: dict[str, str] = {}
    for f in files:
        key = f"raw/{company.id}/{now:%Y}/{now:%m}/{uuid.uuid4()}.xml"
        storage.put(key, f.data, "application/xml")
        keys.append(key)
        names[key] = f.name
    storage.put(
        _manifest_key(company.id, batch_id),
        json.dumps(names, ensure_ascii=False).encode(),
        "application/json",
    )
    batch = IngestionBatch(
        id=batch_id,
        company_id=company.id,
        status="pending",
        original_filename=original_filename[:255],
        storage_keys=keys,
        total_files=len(keys),
        created_by=user_id,
    )
    db.add(batch)
    db.flush()
    return batch


def _manifest_key(company_id: uuid.UUID, batch_id: uuid.UUID) -> str:
    return f"raw/{company_id}/batches/{batch_id}.json"


# ----- processamento (worker) ----------------------------------------------------


@dataclass(frozen=True)
class CompanySnapshot:
    id: uuid.UUID
    cnpj: str


@dataclass(frozen=True)
class FileOutcome:
    status: str  # "ok" | "duplicate" | "failed"
    error: dict[str, Any] | None = None


def _direction(doc: ParsedDocument, company: CompanySnapshot) -> str | None:
    if doc.issuer_cnpj == company.cnpj:
        return "outbound"
    if doc.recipient_cnpj == company.cnpj:
        return "inbound"
    return None


def _context(doc: ParsedDocument, direction: str | None, engine: Engine | None) -> Any:
    settings = get_settings()
    return catalog.DocumentContext(
        doc=doc,
        direction=direction,
        engine=engine,
        today=catalog.today_br(),
        mandatory_from=settings.cbs_ibs_mandatory_from,
        tolerance=settings.tax_tolerance,
    )


def _record_fatal(
    db: Session, company: CompanySnapshot, issues: list[catalog.IssueDraft], name: str
) -> None:
    for draft in issues:
        details = {**draft.details, "file": name}
        exists = db.scalar(
            select(func.count())
            .select_from(Issue)
            .where(
                Issue.company_id == company.id,
                Issue.document_id.is_(None),
                Issue.code == draft.code,
                Issue.details["access_key"].astext == str(details.get("access_key")),
            )
        )
        if not exists:
            db.add(
                Issue(
                    company_id=company.id,
                    code=draft.code,
                    severity=draft.severity,
                    message=draft.message,
                    details=details,
                )
            )


def _persist(
    db: Session,
    company: CompanySnapshot,
    doc: ParsedDocument,
    direction: str,
    key: str,
    batch_id: uuid.UUID,
    issues: list[catalog.IssueDraft],
) -> None:
    document = FiscalDocument(
        company_id=company.id,
        batch_id=batch_id,
        access_key=doc.access_key,
        doc_type=doc.doc_type,
        direction=direction,
        issue_date=doc.issue_date,
        issuer_cnpj=doc.issuer_cnpj,
        issuer_name=doc.issuer_name,
        issuer_regime=doc.issuer_regime,
        recipient_cnpj=doc.recipient_cnpj,
        recipient_name=doc.recipient_name,
        total_amount=doc.total_amount,
        cbs_amount=doc.cbs_amount,
        ibs_state_amount=doc.ibs_state_amount,
        ibs_city_amount=doc.ibs_city_amount,
        has_tax_group=doc.has_tax_group,
        raw_storage_key=key,
        parse_version=doc.parse_version,
    )
    db.add(document)
    db.flush()
    item_ids: dict[int, uuid.UUID] = {}
    for it in doc.items:
        row = FiscalDocumentItem(
            document_id=document.id,
            company_id=company.id,
            item_number=it.item_number,
            description=it.description[:500],
            ncm=it.ncm,
            nbs=it.nbs,
            cfop=it.cfop[:4] if it.cfop else None,
            c_class_trib=it.c_class_trib,
            cst_ibs_cbs=it.cst_ibs_cbs,
            quantity=it.quantity,
            unit_price=it.unit_price,
            gross_amount=it.gross_amount,
            discount_amount=it.discount_amount,
            cbs_base=it.cbs_base,
            cbs_rate=it.cbs_rate,
            cbs_amount=it.cbs_amount,
            ibs_base=it.ibs_base,
            ibs_state_rate=it.ibs_state_rate,
            ibs_city_rate=it.ibs_city_rate,
            ibs_amount=it.ibs_amount,
        )
        db.add(row)
        db.flush()
        item_ids[it.item_number] = row.id
    for draft in issues:
        db.add(
            Issue(
                company_id=company.id,
                document_id=document.id,
                item_id=item_ids.get(draft.item_number) if draft.item_number else None,
                code=draft.code,
                severity=draft.severity,
                message=draft.message,
                details=draft.details,
            )
        )


def process_file(
    db: Session,
    company: CompanySnapshot,
    batch_id: uuid.UUID,
    key: str,
    name: str,
    engine: Engine | None,
) -> FileOutcome:
    try:
        data = get_storage().get(key)
        doc = parse_document(parse_xml(data))
    except (UnsafeInputError, StorageError) as exc:
        code = getattr(exc, "code", "storage_error")
        return FileOutcome("failed", {"file": name, "code": code, "message": str(exc)})

    direction = _direction(doc, company)
    ctx = _context(doc, direction, engine)
    fatal = catalog.run(ctx, fatal=True)
    if fatal:
        _record_fatal(db, company, fatal, name)
        return FileOutcome(
            "failed",
            {"file": name, "code": fatal[0].code, "message": fatal[0].message},
        )
    if direction is None:
        return FileOutcome(
            "failed",
            {
                "file": name,
                "code": "direction_mismatch",
                "message": "a empresa não é emitente nem destinatária desta nota",
            },
        )
    exists = db.scalar(
        select(FiscalDocument.id).where(
            FiscalDocument.company_id == company.id,
            FiscalDocument.access_key == doc.access_key,
        )
    )
    if exists:
        return FileOutcome("duplicate")
    _persist(db, company, doc, direction, key, batch_id, catalog.run(ctx, fatal=False))
    return FileOutcome("ok")


def _bump(db: Session, batch_id: uuid.UUID, outcome: FileOutcome) -> None:
    values: dict[str, Any] = {"processed": IngestionBatch.processed + 1}
    if outcome.status == "ok":
        values["succeeded"] = IngestionBatch.succeeded + 1
    elif outcome.status == "duplicate":
        values["duplicates"] = IngestionBatch.duplicates + 1
    else:
        values["failed"] = IngestionBatch.failed + 1
    db.execute(update(IngestionBatch).where(IngestionBatch.id == batch_id).values(**values))
    if outcome.error is not None:
        batch = db.get(IngestionBatch, batch_id)
        if batch is not None and len(batch.errors) < MAX_BATCH_ERRORS:
            batch.errors = [*batch.errors, outcome.error]


def flag_out_of_window(db: Session, company_id: uuid.UUID, batch_id: uuid.UUID) -> int:
    """VAL-010 (janela): notas do lote longe da mediana das datas do lote."""
    rows = db.execute(
        select(FiscalDocument.id, FiscalDocument.issue_date).where(
            FiscalDocument.batch_id == batch_id
        )
    ).all()
    if len(rows) < 3:
        return 0
    ordinals = sorted(d.toordinal() for _, d in rows)
    reference = date.fromordinal(int(statistics.median_low(ordinals)))
    window = get_settings().analysis_window_months
    rule = catalog.OutOfPeriod()
    flagged = 0
    already = set(
        db.scalars(
            select(Issue.document_id).where(
                Issue.company_id == company_id,
                Issue.code == rule.code,
                Issue.document_id.in_([doc_id for doc_id, _ in rows]),
            )
        )
    )
    for doc_id, issue_date in rows:
        if doc_id in already or not rule.out_of_window(issue_date, reference, window):
            continue
        draft = rule.window_issue(issue_date, reference, window)
        db.add(
            Issue(
                company_id=company_id,
                document_id=doc_id,
                code=draft.code,
                severity=draft.severity,
                message=draft.message,
                details=draft.details,
            )
        )
        flagged += 1
    return flagged


@task("ingest_batch")
def ingest_batch(batch_id: str, company_id: str) -> None:
    bid, cid = uuid.UUID(batch_id), uuid.UUID(company_id)
    with scoped_session(company_ids=[cid]) as db:
        batch = db.get(IngestionBatch, bid)
        company_row = db.get(Company, cid)
        if batch is None or company_row is None:
            log.warning("ingestion.batch_not_found", batch_id=batch_id)
            return
        batch.status = "processing"
        keys = list(batch.storage_keys)
        company = CompanySnapshot(company_row.id, company_row.cnpj)
        try:
            engine: Engine | None = get_engine(db)
        except TaxEngineError:
            engine = None
    try:
        names: dict[str, str] = json.loads(get_storage().get(_manifest_key(cid, bid)))
    except (StorageError, ValueError):
        names = {}

    for key in keys:
        name = names.get(key, key.rsplit("/", 1)[-1])
        try:
            with scoped_session(company_ids=[cid]) as db:
                outcome = process_file(db, company, bid, key, name, engine)
                _bump(db, bid, outcome)
        except IntegrityError:  # mesma nota gravada por outro lote em paralelo
            with scoped_session(company_ids=[cid]) as db:
                _bump(db, bid, FileOutcome("duplicate"))
        except Exception as exc:  # erro inesperado num arquivo não derruba o lote
            log.exception("ingestion.file_error", batch_id=batch_id)
            with scoped_session(company_ids=[cid]) as db:
                _bump(
                    db,
                    bid,
                    FileOutcome(
                        "failed",
                        {"file": name, "code": "internal_error", "message": type(exc).__name__},
                    ),
                )

    with scoped_session(company_ids=[cid]) as db:
        flag_out_of_window(db, cid, bid)
        batch = db.get(IngestionBatch, bid)
        if batch is not None:
            if batch.failed == 0:
                batch.status = "done"
            elif batch.failed >= batch.total_files:
                batch.status = "failed"
            else:
                batch.status = "partial"
            batch.finished_at = datetime.now(UTC)
            log.info(
                "ingestion.batch_finished",
                batch_id=batch_id,
                status=batch.status,
                succeeded=batch.succeeded,
                duplicates=batch.duplicates,
                failed=batch.failed,
            )
