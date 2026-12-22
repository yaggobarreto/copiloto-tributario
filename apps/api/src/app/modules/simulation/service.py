"""Orquestra as simulações: banco → tax-engine → tabela `simulation` (+ auditoria).

Toda simulação grava entrada (incluindo os itens enviados ao motor), saída completa com
`trace`, `rule_set_version` e `engine_version` (SPEC §12, ADR-005).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import (
    Company,
    FiscalDocument,
    FiscalDocumentItem,
    PortfolioRun,
    Simulation,
)
from app.db.session import scoped_session
from app.modules import audit
from app.modules.rules import get_engine
from app.modules.simulation.schemas import PricingRequest, ProductOut, RegimeRequest
from app.modules.validation.risk import current_scenario, variation_from_output
from app.workers.queue import task
from tax_engine import (
    CompanyProfile,
    Engine,
    OperationItem,
    Period,
    PricingInput,
    TaxContext,
)
from tax_engine.models import CbsIbsOption

log = get_logger("simulation")
ITEM_COLUMNS = (
    "description",
    "ncm",
    "nbs",
    "c_class_trib",
    "gross_amount",
    "discount_amount",
    "issue_date",
    "counterparty_regime",
    "counterparty_is_business",
)
SUPPLIER_OPTION: dict[str, CbsIbsOption] = {"simples": "simples_padrao", "normal": "regular"}


def profile_of(company: Company) -> CompanyProfile:
    return CompanyProfile(
        regime=company.tax_regime,  # type: ignore[arg-type]
        state=company.state,
        sector_profile=company.sector_profile,
        cbs_ibs_option=company.cbs_ibs_option,  # type: ignore[arg-type]
    )


def _items(
    db: Session, company_id: uuid.UUID, req: RegimeRequest
) -> tuple[list[OperationItem], list[OperationItem], int]:
    rows = db.execute(
        select(FiscalDocument, FiscalDocumentItem)
        .join(FiscalDocumentItem, FiscalDocumentItem.document_id == FiscalDocument.id)
        .where(
            FiscalDocument.company_id == company_id,
            FiscalDocument.issue_date >= req.period_start,
            FiscalDocument.issue_date <= req.period_end,
        )
        .order_by(FiscalDocument.issue_date, FiscalDocument.id, FiscalDocumentItem.item_number)
    ).all()
    sales: list[OperationItem] = []
    purchases: list[OperationItem] = []
    documents: set[uuid.UUID] = set()
    for doc, item in rows:
        documents.add(doc.id)
        discount = min(item.discount_amount, item.gross_amount)
        common: dict[str, Any] = {
            "description": item.description,
            "ncm": item.ncm,
            "nbs": item.nbs,
            "c_class_trib": item.c_class_trib,
            "gross_amount": item.gross_amount,
            "discount_amount": discount,
            "issue_date": req.projection_date or doc.issue_date,
        }
        if doc.direction == "outbound":
            sales.append(
                OperationItem(**common, counterparty_is_business=doc.recipient_cnpj is not None)
            )
        else:
            purchases.append(
                OperationItem(
                    **common, counterparty_regime=SUPPLIER_OPTION.get(doc.issuer_regime or "")
                )
            )
    return sales, purchases, len(documents)


def _compact(items: Sequence[OperationItem]) -> dict[str, Any]:
    rows = []
    for it in items:
        data = it.model_dump(mode="json")
        rows.append([data[c] for c in ITEM_COLUMNS])
    return {"columns": list(ITEM_COLUMNS), "rows": rows}


def _store(
    db: Session,
    company: Company,
    kind: str,
    input_: dict[str, Any],
    output: dict[str, Any],
    engine: Engine,
    user_id: uuid.UUID | None,
    ip: str | None = None,
) -> Simulation:
    sim = Simulation(
        company_id=company.id,
        kind=kind,
        input=input_,
        output=output,
        rule_set_version=str(output["rule_set_version"]),
        engine_version=str(output["engine_version"]),
        created_by=user_id,
    )
    db.add(sim)
    db.flush()
    audit.record(
        db,
        f"simulation.{kind}",
        actor_user_id=user_id,
        firm_id=company.firm_id,
        company_id=company.id,
        target_type="simulation",
        target_id=sim.id,
        metadata={"rule_set_version": sim.rule_set_version, "engine_version": sim.engine_version},
        ip=ip,
    )
    return sim


def run_regime(
    db: Session,
    company: Company,
    req: RegimeRequest,
    *,
    user_id: uuid.UUID | None,
    ip: str | None = None,
) -> Simulation:
    engine = get_engine(db)
    sales, purchases, documents = _items(db, company.id, req)
    profile = profile_of(company)
    period = (
        Period(start=req.projection_date, end=req.projection_date)
        if req.projection_date
        else Period(start=req.period_start, end=req.period_end)
    )
    result = engine.compare_regimes(profile, period, sales, purchases)
    output = result.model_dump(mode="json")
    scenario = current_scenario(company)
    variation, _ = variation_from_output(output, scenario)
    output["summary"] = {
        "current_scenario": scenario,
        "estimated_variation_pct": str(variation) if variation is not None else None,
        "documents": documents,
        "sales_items": len(sales),
        "purchase_items": len(purchases),
    }
    input_ = {
        "period_start": req.period_start.isoformat(),
        "period_end": req.period_end.isoformat(),
        "projection_date": req.projection_date.isoformat() if req.projection_date else None,
        "profile": profile.model_dump(mode="json"),
        "documents": documents,
        "sales": _compact(sales),
        "purchases": _compact(purchases),
    }
    return _store(db, company, "regime", input_, output, engine, user_id, ip)


def run_pricing(
    db: Session,
    company: Company,
    req: PricingRequest,
    *,
    user_id: uuid.UUID | None,
    ip: str | None = None,
) -> Simulation:
    engine = get_engine(db)
    data = PricingInput(
        reference_date=req.reference_date,
        unit_cost=req.unit_cost,
        variable_expenses_pct=req.variable_expenses_pct,
        target_margin_pct=req.target_margin_pct,
        price=req.price,
        unit_credits=req.unit_credits,
        ncm=req.ncm,
        nbs=req.nbs,
        c_class_trib=req.c_class_trib,
        context=TaxContext(
            regime=company.tax_regime,  # type: ignore[arg-type]
            state=company.state,
            sector_profile=company.sector_profile,
        ),
    )
    if req.price is not None:
        result = engine.margin_at_price(data)
    else:
        result = engine.price_for_target_margin(data)
    output = result.model_dump(mode="json")
    output["product_ref"] = req.product_ref
    input_ = {**req.model_dump(mode="json"), "profile": profile_of(company).model_dump(mode="json")}
    return _store(db, company, "pricing", input_, output, engine, user_id, ip)


def top_products(db: Session, company_id: uuid.UUID, limit: int) -> list[ProductOut]:
    """Produtos e serviços vendidos com maior receita, agrupados por descrição, NCM e NBS."""
    revenue = func.sum(FiscalDocumentItem.gross_amount - FiscalDocumentItem.discount_amount)
    quantity = func.sum(FiscalDocumentItem.quantity)
    rows = db.execute(
        select(
            FiscalDocumentItem.description,
            FiscalDocumentItem.ncm,
            FiscalDocumentItem.nbs,
            func.max(FiscalDocumentItem.c_class_trib),
            quantity,
            revenue,
        )
        .join(FiscalDocument, FiscalDocument.id == FiscalDocumentItem.document_id)
        .where(FiscalDocument.company_id == company_id, FiscalDocument.direction == "outbound")
        .group_by(FiscalDocumentItem.description, FiscalDocumentItem.ncm, FiscalDocumentItem.nbs)
        .order_by(revenue.desc())
        .limit(limit)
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


def summary_of(sim: Simulation) -> dict[str, Any]:
    out = sim.output
    if sim.kind == "regime":
        current = out.get("summary", {}).get("current_scenario")
        scenarios = {s["scenario"]: s for s in out.get("scenarios", [])}
        cur = scenarios.get(current or "", {})
        return {
            "period_start": sim.input.get("period_start"),
            "period_end": sim.input.get("period_end"),
            "projection_date": sim.input.get("projection_date"),
            "current_scenario": current,
            "lowest_burden": out.get("lowest_burden"),
            "current_net_total": cur.get("net_total"),
            "current_effective_rate": cur.get("effective_rate"),
            "estimated_variation_pct": out.get("summary", {}).get("estimated_variation_pct"),
        }
    return {
        "product_ref": out.get("product_ref"),
        "final_price": out.get("final_price"),
        "margin_pct": out.get("margin_pct"),
        "effective_tax_rate": out.get("effective_tax_rate"),
    }


# ----- carteira -------------------------------------------------------------------


def create_portfolio_run(
    db: Session, firm_id: uuid.UUID, req_input: dict[str, Any], user_id: uuid.UUID
) -> PortfolioRun:
    company_ids = list(db.scalars(select(Company.id).where(Company.firm_id == firm_id)))
    run = PortfolioRun(
        firm_id=firm_id,
        status="pending",
        input=req_input,
        total=len(company_ids),
        created_by=user_id,
    )
    db.add(run)
    db.flush()
    return run


def _ranking_row(company: Company, sim: Simulation) -> dict[str, Any]:
    s = summary_of(sim)
    return {
        "company_id": str(company.id),
        "company_name": company.trade_name or company.legal_name,
        "tax_regime": company.tax_regime,
        "simulation_id": str(sim.id),
        **{
            k: s[k]
            for k in (
                "current_scenario",
                "lowest_burden",
                "current_net_total",
                "current_effective_rate",
                "estimated_variation_pct",
            )
        },
        "revenue": next((x["revenue"] for x in sim.output.get("scenarios", [])), "0"),
    }


def _sort_key(row: dict[str, Any]) -> tuple[Decimal, Decimal]:
    variation = Decimal(row["estimated_variation_pct"] or 0)
    rate = Decimal(row["current_effective_rate"] or 0)
    return (-variation, -rate)


@task("portfolio_run")
def portfolio_run(run_id: str, firm_id: str, user_id: str | None = None) -> None:
    rid, fid = uuid.UUID(run_id), uuid.UUID(firm_id)
    uid = uuid.UUID(user_id) if user_id else None
    with scoped_session(firm_ids=[fid]) as db:
        run = db.get(PortfolioRun, rid)
        if run is None:
            log.warning("portfolio.run_not_found", run_id=run_id)
            return
        run.status = "processing"
        req = RegimeRequest.model_validate(run.input)
        company_ids = list(db.scalars(select(Company.id).where(Company.firm_id == fid)))
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for cid in company_ids:
        try:
            with scoped_session(firm_ids=[fid], company_ids=company_ids) as db:
                company = db.get(Company, cid)
                if company is None:
                    continue
                sim = run_regime(db, company, req, user_id=uid)
                rows.append(_ranking_row(company, sim))
                db.get(PortfolioRun, rid).done += 1  # type: ignore[union-attr]
        except Exception as exc:  # uma empresa com problema não derruba a carteira
            log.warning("portfolio.company_failed", company_id=str(cid), error=type(exc).__name__)
            errors.append({"company_id": str(cid), "message": str(exc)[:300]})
            with scoped_session(firm_ids=[fid]) as db:
                db.get(PortfolioRun, rid).failed += 1  # type: ignore[union-attr]
    rows.sort(key=_sort_key)
    with scoped_session(firm_ids=[fid]) as db:
        run = db.get(PortfolioRun, rid)
        if run is None:
            return
        run.result = {"ranking": rows, "errors": errors}
        run.status = "done" if not errors else ("failed" if not rows else "partial")
        run.finished_at = datetime.now(UTC)
        audit.record(
            db,
            "simulation.portfolio",
            actor_user_id=uid,
            firm_id=fid,
            target_type="portfolio_run",
            target_id=rid,
            metadata={"companies": len(rows), "failed": len(errors)},
        )


def default_period(db: Session, company_id: uuid.UUID) -> tuple[date | None, date | None]:
    """Até 6 meses terminando no último mês com volume relevante de notas.

    Meses isolados com poucas notas (ex.: datas digitadas erradas, VAL-010) são ignorados.
    """
    month = func.date_trunc("month", FiscalDocument.issue_date)
    rows = db.execute(
        select(month, func.count()).where(FiscalDocument.company_id == company_id).group_by(month)
    ).all()
    if not rows:
        return None, None
    peak = max(int(n) for _, n in rows)
    relevant = sorted(m.date() for m, n in rows if int(n) * 5 >= peak)
    last = relevant[-1]
    first_index = last.year * 12 + last.month - 1 - 5
    start = date(first_index // 12, first_index % 12 + 1, 1)
    start = max(start, relevant[0])
    next_month = last.year * 12 + last.month
    end = date(next_month // 12, next_month % 12 + 1, 1) - timedelta(days=1)
    return start, end
