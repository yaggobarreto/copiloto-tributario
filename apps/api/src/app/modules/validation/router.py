"""Inconsistências das notas (SPEC §11 e §14)."""

import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select

from app.core.deps import TenantDep
from app.core.errors import AppError, not_found
from app.core.pagination import Page, clamp_limit, decode_cursor, encode_cursor
from app.db.models import ValidationIssue
from app.modules import audit
from app.modules.ingestion.schemas import IssueOut
from app.modules.validation.catalog import catalog_info

router = APIRouter(tags=["validation"])
IssueStatus = Literal["open", "acknowledged", "resolved"]
Severity = Literal["info", "warning", "error"]


class IssueUpdate(BaseModel):
    status: IssueStatus


class IssueGroup(BaseModel):
    code: str
    severity: str
    title: str
    open: int
    total: int


class CatalogEntry(BaseModel):
    code: str
    severity: str
    title: str


@router.get("/validation/catalog", response_model=list[CatalogEntry])
def get_catalog() -> list[dict[str, str]]:
    return catalog_info()


@router.get("/companies/{company_id}/issues", response_model=Page[IssueOut])
def list_issues(
    company_id: uuid.UUID,
    t: TenantDep,
    severity: Severity | None = None,
    status: IssueStatus | None = None,
    code: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> Page[IssueOut]:
    t.company(company_id)
    limit = clamp_limit(limit)
    stmt = select(ValidationIssue).where(ValidationIssue.company_id == company_id)
    if severity:
        stmt = stmt.where(ValidationIssue.severity == severity)
    if status:
        stmt = stmt.where(ValidationIssue.status == status)
    if code:
        stmt = stmt.where(ValidationIssue.code == code)
    after = decode_cursor(cursor)
    if after:
        try:
            last_code, last_id = str(after[0]), uuid.UUID(after[1])
        except (ValueError, IndexError, TypeError) as exc:
            raise AppError(400, "invalid_cursor", "cursor inválido") from exc
        stmt = stmt.where(
            or_(
                ValidationIssue.code > last_code,
                and_(ValidationIssue.code == last_code, ValidationIssue.id > last_id),
            )
        )
    rows = list(
        t.db.scalars(stmt.order_by(ValidationIssue.code, ValidationIssue.id).limit(limit + 1))
    )
    page, more = rows[:limit], len(rows) > limit
    return Page[IssueOut](
        items=[IssueOut.model_validate(i) for i in page],
        next_cursor=encode_cursor([page[-1].code, page[-1].id]) if more and page else None,
    )


@router.get("/companies/{company_id}/issues/summary", response_model=list[IssueGroup])
def issues_summary(company_id: uuid.UUID, t: TenantDep) -> list[IssueGroup]:
    t.company(company_id)
    titles = {c["code"]: c["title"] for c in catalog_info()}
    rows = t.db.execute(
        select(
            ValidationIssue.code,
            ValidationIssue.severity,
            func.count().filter(ValidationIssue.status == "open"),
            func.count(),
        )
        .where(ValidationIssue.company_id == company_id)
        .group_by(ValidationIssue.code, ValidationIssue.severity)
        .order_by(ValidationIssue.code)
    ).all()
    return [
        IssueGroup(code=code, severity=sev, title=titles.get(code, code), open=int(o), total=int(n))
        for code, sev, o, n in rows
    ]


@router.patch("/issues/{issue_id}", response_model=IssueOut)
def update_issue(issue_id: uuid.UUID, body: IssueUpdate, t: TenantDep) -> ValidationIssue:
    issue = t.db.get(ValidationIssue, issue_id)
    if issue is None or not t.ctx.can_access_company(issue.company_id):
        raise not_found("inconsistência")
    previous = issue.status
    issue.status = body.status
    audit.record(
        t.db,
        "issue.status_update",
        actor_user_id=t.user.id,
        company_id=issue.company_id,
        target_type="validation_issue",
        target_id=issue.id,
        metadata={"from": previous, "to": body.status, "code": issue.code},
        ip=t.ip,
    )
    t.db.flush()
    return issue
