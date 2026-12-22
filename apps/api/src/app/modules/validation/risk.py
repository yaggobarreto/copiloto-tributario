"""Semáforo de risco por empresa (SPEC §11).

- vermelho: issue `error` aberta, ou variação estimada de carga acima do limite configurado;
- amarelo: issue `warning` aberta, ou decisão de regime pendente (Simples sem opção de CBS/IBS);
- verde: sem pendências relevantes.

"Variação estimada de carga" = quanto a carga líquida de CBS/IBS do cenário atual da empresa
excede a do cenário de menor carga, na última simulação de regime: (atual - menor) / atual.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Company, Simulation, ValidationIssue

RiskLevel = Literal["red", "yellow", "green"]


class CompanyRisk(BaseModel):
    level: RiskLevel
    open_errors: int
    open_warnings: int
    open_infos: int
    pending_regime_decision: bool
    estimated_variation_pct: Decimal | None
    lowest_burden_scenario: str | None
    last_simulation_at: datetime | None


def current_scenario(company: Company) -> str:
    if company.cbs_ibs_option:
        return company.cbs_ibs_option
    return "simples_padrao" if company.tax_regime == "simples" else "regular"


def variation_from_output(
    output: dict[str, Any], scenario: str
) -> tuple[Decimal | None, str | None]:
    scenarios = {s["scenario"]: Decimal(str(s["net_total"])) for s in output.get("scenarios", [])}
    lowest = output.get("lowest_burden")
    if scenario not in scenarios or lowest not in scenarios:
        return None, lowest
    current, best = scenarios[scenario], scenarios[lowest]
    if current <= 0:
        return Decimal(0), lowest
    return ((current - best) / current).quantize(Decimal("0.0001")), lowest


def compute_risks(db: Session, companies: Iterable[Company]) -> dict[uuid.UUID, CompanyRisk]:
    companies = list(companies)
    ids = [c.id for c in companies]
    if not ids:
        return {}
    counts: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    rows = db.execute(
        select(ValidationIssue.company_id, ValidationIssue.severity, func.count())
        .where(ValidationIssue.company_id.in_(ids), ValidationIssue.status == "open")
        .group_by(ValidationIssue.company_id, ValidationIssue.severity)
    ).all()
    for company_id, severity, count in rows:
        counts[company_id][severity] = int(count)

    latest = {
        s.company_id: s
        for s in db.scalars(
            select(Simulation)
            .where(Simulation.company_id.in_(ids), Simulation.kind == "regime")
            .order_by(Simulation.company_id, Simulation.created_at.desc())
            .ext(distinct_on(Simulation.company_id))
        )
    }
    threshold = get_settings().risk_variation_threshold
    result: dict[uuid.UUID, CompanyRisk] = {}
    for company in companies:
        c = counts[company.id]
        sim = latest.get(company.id)
        variation, lowest = (
            variation_from_output(sim.output, current_scenario(company)) if sim else (None, None)
        )
        pending = company.tax_regime == "simples" and company.cbs_ibs_option is None
        level: RiskLevel = "green"
        if c["error"] or (variation is not None and variation > threshold):
            level = "red"
        elif c["warning"] or pending:
            level = "yellow"
        result[company.id] = CompanyRisk(
            level=level,
            open_errors=c["error"],
            open_warnings=c["warning"],
            open_infos=c["info"],
            pending_regime_decision=pending,
            estimated_variation_pct=variation,
            lowest_burden_scenario=lowest,
            last_simulation_at=sim.created_at if sim else None,
        )
    return result
