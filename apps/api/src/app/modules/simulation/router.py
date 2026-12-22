"""Simulações de regime, preço/margem e carteira (SPEC §12 e §14)."""

import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.config import get_settings
from app.core.deps import TenantDep
from app.core.errors import AppError, not_found
from app.core.pagination import clamp_limit
from app.db.models import (
    FiscalDocument,
    FiscalDocumentItem,
    PortfolioRun,
    Simulation,
    ValidationIssue,
)
from app.modules.simulation import service
from app.modules.simulation.schemas import (
    CompanyOverview,
    PortfolioRequest,
    PortfolioRunOut,
    PricingRequest,
    ProductOut,
    RegimeRequest,
    SimulationListItem,
    SimulationOut,
)
from app.modules.validation.risk import current_scenario
from app.workers.queue import enqueue

router = APIRouter(tags=["simulation"])


def _list_item(sim: Simulation) -> SimulationListItem:
    return SimulationListItem(
        id=sim.id,
        kind=sim.kind,
        summary=service.summary_of(sim),
        rule_set_version=sim.rule_set_version,
        engine_version=sim.engine_version,
        created_at=sim.created_at,
    )


@router.post(
    "/companies/{company_id}/simulations/regime", response_model=SimulationOut, status_code=201
)
def simulate_regime(company_id: uuid.UUID, body: RegimeRequest, t: TenantDep) -> Simulation:
    company = t.company(company_id)
    t.require_company_staff(company)
    return service.run_regime(t.db, company, body, user_id=t.user.id, ip=t.ip)


@router.post(
    "/companies/{company_id}/simulations/pricing", response_model=SimulationOut, status_code=201
)
def simulate_pricing(company_id: uuid.UUID, body: PricingRequest, t: TenantDep) -> Simulation:
    company = t.company(company_id)
    t.require_company_staff(company)
    return service.run_pricing(t.db, company, body, user_id=t.user.id, ip=t.ip)


@router.get("/simulations/{simulation_id}", response_model=SimulationOut)
def get_simulation(simulation_id: uuid.UUID, t: TenantDep) -> Simulation:
    sim = t.db.get(Simulation, simulation_id)
    if sim is None or not t.ctx.can_access_company(sim.company_id):
        raise not_found("simulação")
    return sim


@router.get("/companies/{company_id}/simulations", response_model=list[SimulationListItem])
def list_simulations(
    company_id: uuid.UUID,
    t: TenantDep,
    kind: Literal["regime", "pricing"] | None = None,
    limit: int = 20,
) -> list[SimulationListItem]:
    t.company(company_id)
    stmt = select(Simulation).where(Simulation.company_id == company_id)
    if kind:
        stmt = stmt.where(Simulation.kind == kind)
    sims = t.db.scalars(stmt.order_by(Simulation.created_at.desc()).limit(clamp_limit(limit)))
    return [_list_item(s) for s in sims]


@router.post(
    "/firms/{firm_id}/simulations/portfolio", response_model=PortfolioRunOut, status_code=202
)
def simulate_portfolio(firm_id: uuid.UUID, body: PortfolioRequest, t: TenantDep) -> PortfolioRun:
    t.require_firm(firm_id)
    try:
        RegimeRequest.model_validate(body.model_dump())
    except ValueError as exc:
        raise AppError(422, "validation_error", "período inválido") from exc
    run = service.create_portfolio_run(t.db, firm_id, body.model_dump(mode="json"), t.user.id)
    t.db.commit()
    enqueue("portfolio_run", run_id=str(run.id), firm_id=str(firm_id), user_id=str(t.user.id))
    return run


@router.get("/portfolio-runs/{run_id}", response_model=PortfolioRunOut)
def get_portfolio_run(run_id: uuid.UUID, t: TenantDep) -> PortfolioRun:
    run = t.db.get(PortfolioRun, run_id)
    if run is None or t.ctx.firm_role(run.firm_id) is None:
        raise not_found("simulação de carteira")
    return run


@router.get("/firms/{firm_id}/portfolio-runs", response_model=list[PortfolioRunOut])
def list_portfolio_runs(firm_id: uuid.UUID, t: TenantDep, limit: int = 5) -> list[PortfolioRun]:
    t.require_firm(firm_id)
    return list(
        t.db.scalars(
            select(PortfolioRun)
            .where(PortfolioRun.firm_id == firm_id)
            .order_by(PortfolioRun.created_at.desc())
            .limit(clamp_limit(limit))
        )
    )


@router.get("/companies/{company_id}/products", response_model=list[ProductOut])
def list_products(company_id: uuid.UUID, t: TenantDep, limit: int = 20) -> list[ProductOut]:
    """Produtos e serviços mais vendidos (base para a simulação de preço)."""
    t.company(company_id)
    revenue = func.sum(FiscalDocumentItem.gross_amount - FiscalDocumentItem.discount_amount)
    quantity = func.sum(FiscalDocumentItem.quantity)
    rows = t.db.execute(
        select(
            FiscalDocumentItem.description,
            FiscalDocumentItem.ncm,
            FiscalDocumentItem.nbs,
            FiscalDocumentItem.c_class_trib,
            quantity,
            revenue,
        )
        .join(FiscalDocument, FiscalDocument.id == FiscalDocumentItem.document_id)
        .where(FiscalDocument.company_id == company_id, FiscalDocument.direction == "outbound")
        .group_by(
            FiscalDocumentItem.description,
            FiscalDocumentItem.ncm,
            FiscalDocumentItem.nbs,
            FiscalDocumentItem.c_class_trib,
        )
        .order_by(revenue.desc())
        .limit(clamp_limit(limit))
    ).all()
    return [
        ProductOut(
            description=d,
            ncm=ncm,
            nbs=nbs,
            c_class_trib=cct,
            quantity=q,
            revenue=r,
            average_unit_price=(r / q).quantize(Decimal("0.01")) if q else Decimal(0),
        )
        for d, ncm, nbs, cct, q, r in rows
    ]


@router.get("/companies/{company_id}/overview", response_model=CompanyOverview)
def company_overview(company_id: uuid.UUID, t: TenantDep) -> CompanyOverview:
    company = t.company(company_id)
    start, end = service.default_period(t.db, company_id)
    zero = Decimal(0)
    revenue = purchases = highlighted = zero
    documents = 0
    if start and end:
        rows = t.db.execute(
            select(
                FiscalDocument.direction,
                func.count(),
                func.sum(FiscalDocument.total_amount),
                func.sum(
                    func.coalesce(FiscalDocument.cbs_amount, 0)
                    + func.coalesce(FiscalDocument.ibs_state_amount, 0)
                    + func.coalesce(FiscalDocument.ibs_city_amount, 0)
                ),
            )
            .where(
                FiscalDocument.company_id == company_id,
                FiscalDocument.issue_date >= start,
                FiscalDocument.issue_date <= end,
            )
            .group_by(FiscalDocument.direction)
        ).all()
        for direction, count, total, taxes in rows:
            documents += int(count)
            if direction == "outbound":
                revenue, highlighted = total or zero, taxes or zero
            else:
                purchases = total or zero
    issues = dict(
        t.db.execute(
            select(ValidationIssue.severity, func.count())
            .where(ValidationIssue.company_id == company_id, ValidationIssue.status == "open")
            .group_by(ValidationIssue.severity)
        ).all()
    )
    last = t.db.scalars(
        select(Simulation)
        .where(Simulation.company_id == company_id, Simulation.kind == "regime")
        .order_by(Simulation.created_at.desc())
        .limit(1)
    ).first()
    estimated = None
    if last is not None:
        net = service.summary_of(last).get("current_net_total")
        estimated = Decimal(net) if net is not None else None
    return CompanyOverview(
        period_start=start,
        period_end=end,
        documents=documents,
        revenue=revenue,
        purchases=purchases,
        highlighted_cbs_ibs=highlighted,
        open_issues={k: int(v) for k, v in issues.items()},
        last_regime_simulation=_list_item(last) if last else None,
        estimated_net_cbs_ibs=estimated,
        current_scenario=current_scenario(company),
        rule_set_version=get_settings().rule_set_version,
    )
