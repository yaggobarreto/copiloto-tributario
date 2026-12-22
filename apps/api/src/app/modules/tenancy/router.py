"""/me, escritórios e empresas."""

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import TenantDep
from app.core.errors import AppError
from app.core.pagination import Page, clamp_limit, decode_cursor, encode_cursor
from app.db.models import AccountingFirm, Company, Membership
from app.modules import audit
from app.modules.tenancy.schemas import (
    BrandingUpdate,
    CompanyCreate,
    CompanyListItem,
    CompanyOut,
    CompanyUpdate,
    FirmOut,
    MembershipOut,
    MeResponse,
)
from app.modules.validation.risk import compute_risks

router = APIRouter(tags=["tenancy"])


@router.get("/me", response_model=MeResponse)
def me(t: TenantDep) -> MeResponse:
    memberships = t.db.scalars(select(Membership).where(Membership.user_id == t.user.id)).all()
    out: list[MembershipOut] = []
    for m in memberships:
        firm = t.db.get(AccountingFirm, m.firm_id) if m.firm_id else None
        company = t.db.get(Company, m.company_id) if m.company_id else None
        if company and not firm:
            firm = t.db.get(AccountingFirm, company.firm_id)
        out.append(
            MembershipOut(
                role=m.role,
                firm_id=firm.id if firm else None,
                firm_name=firm.name if firm else None,
                company_id=company.id if company else None,
                company_name=(company.trade_name or company.legal_name) if company else None,
            )
        )
    return MeResponse(
        id=t.user.id,
        email=t.user.email,
        full_name=t.user.full_name,
        is_platform_admin=t.user.is_platform_admin,
        memberships=out,
    )


def _firm(t: TenantDep, firm_id: uuid.UUID) -> AccountingFirm:
    firm = t.db.get(AccountingFirm, firm_id)
    if firm is None:
        raise AppError(404, "not_found", "escritório não encontrado")
    return firm


@router.get("/firms/{firm_id}", response_model=FirmOut)
def get_firm(firm_id: uuid.UUID, t: TenantDep) -> AccountingFirm:
    # Empresários veem o escritório da sua empresa (white-label); RLS garante o escopo.
    return _firm(t, firm_id)


@router.patch("/firms/{firm_id}/branding", response_model=FirmOut)
def update_branding(firm_id: uuid.UUID, body: BrandingUpdate, t: TenantDep) -> AccountingFirm:
    t.require_firm(firm_id, admin=True)
    firm = _firm(t, firm_id)
    branding = dict(firm.branding)
    branding.update(body.model_dump(exclude_unset=True))
    firm.branding = branding
    audit.record(
        t.db,
        "firm.branding_update",
        actor_user_id=t.user.id,
        firm_id=firm_id,
        target_type="firm",
        target_id=firm_id,
        metadata={"fields": sorted(body.model_fields_set)},
        ip=t.ip,
    )
    return firm


@router.get("/firms/{firm_id}/companies", response_model=Page[CompanyListItem])
def list_companies(
    firm_id: uuid.UUID,
    t: TenantDep,
    q: str | None = Query(default=None, max_length=100, description="busca por nome ou CNPJ"),
    risk: str | None = Query(default=None, pattern="^(red|yellow|green)$"),
    cursor: str | None = None,
    limit: int = 50,
) -> Page[CompanyListItem]:
    t.require_firm(firm_id)
    stmt = select(Company).where(Company.firm_id == firm_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Company.legal_name.ilike(like),
                Company.trade_name.ilike(like),
                Company.cnpj.like(f"%{q.strip()}%"),
            )
        )
    companies = list(t.db.scalars(stmt.order_by(Company.legal_name, Company.id)))
    risks = compute_risks(t.db, companies)
    items = [
        CompanyListItem.model_validate(
            {**CompanyOut.model_validate(c).model_dump(), "risk": risks[c.id]}
        )
        for c in companies
    ]
    if risk:
        items = [i for i in items if i.risk.level == risk]
    after = decode_cursor(cursor)
    if after:
        items = [i for i in items if (i.legal_name, str(i.id)) > (after[0], after[1])]
    size = clamp_limit(limit)
    page = items[:size]
    next_cursor = (
        encode_cursor([page[-1].legal_name, str(page[-1].id)]) if len(items) > size else None
    )
    return Page[CompanyListItem](items=page, next_cursor=next_cursor)


@router.post("/firms/{firm_id}/companies", response_model=CompanyOut, status_code=201)
def create_company(firm_id: uuid.UUID, body: CompanyCreate, t: TenantDep) -> Company:
    t.require_firm(firm_id)
    company = Company(firm_id=firm_id, **body.model_dump())
    t.db.add(company)
    try:
        with t.db.begin_nested():
            t.db.flush()
    except IntegrityError as exc:
        raise AppError(409, "conflict", "já existe empresa com este CNPJ no escritório") from exc
    audit.record(
        t.db,
        "company.create",
        actor_user_id=t.user.id,
        firm_id=firm_id,
        company_id=company.id,
        target_type="company",
        target_id=company.id,
        ip=t.ip,
    )
    return company


@router.get("/companies/{company_id}", response_model=CompanyListItem)
def get_company(company_id: uuid.UUID, t: TenantDep) -> CompanyListItem:
    company = t.company(company_id)
    risk = compute_risks(t.db, [company])[company.id]
    return CompanyListItem.model_validate(
        {**CompanyOut.model_validate(company).model_dump(), "risk": risk}
    )


@router.patch("/companies/{company_id}", response_model=CompanyOut)
def update_company(company_id: uuid.UUID, body: CompanyUpdate, t: TenantDep) -> Company:
    company = t.company(company_id)
    t.require_company_staff(company)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(company, field, value)
    if company.tax_regime != "simples" and company.cbs_ibs_option in (
        "simples_padrao",
        "simples_hibrido",
    ):
        raise AppError(422, "invalid_option", "opção do Simples exige regime tributário Simples")
    audit.record(
        t.db,
        "company.update",
        actor_user_id=t.user.id,
        firm_id=company.firm_id,
        company_id=company.id,
        target_type="company",
        target_id=company.id,
        metadata={"changes": {k: str(v) for k, v in changes.items()}},
        ip=t.ip,
    )
    return company
