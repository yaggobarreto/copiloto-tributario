"""POST /simulations/{id}/explanation (SPEC §13.2)."""

import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.deps import TenantDep
from app.core.errors import not_found
from app.db.models import Company, Simulation
from app.modules import audit
from app.modules.ai.service import explain

router = APIRouter(tags=["ai"])
DISCLAIMER = "Simulação. Valide com seu contador."


class ExplanationOut(BaseModel):
    simulation_id: uuid.UUID
    content: str
    source: str
    """"ai" (texto gerado e verificado) ou "template" (texto padrão, sem IA)."""
    model: str
    prompt_version: str
    cached: bool
    rule_set_version: str
    disclaimer: str = DISCLAIMER
    created_at: datetime


@router.post("/simulations/{simulation_id}/explanation", response_model=ExplanationOut)
def simulation_explanation(simulation_id: uuid.UUID, t: TenantDep) -> ExplanationOut:
    sim = t.db.get(Simulation, simulation_id)
    if sim is None or not t.ctx.can_access_company(sim.company_id):
        raise not_found("simulação")
    company = t.db.get(Company, sim.company_id)
    if company is None:
        raise not_found("empresa")
    row, cached = explain(t.db, sim, company)
    if not cached:
        audit.record(
            t.db,
            "ai.explanation",
            actor_user_id=t.user.id,
            firm_id=company.firm_id,
            company_id=company.id,
            target_type="simulation",
            target_id=sim.id,
            metadata={"source": row.source, "model": row.model},
            ip=t.ip,
        )
    return ExplanationOut(
        simulation_id=sim.id,
        content=row.content,
        source=row.source,
        model=row.model,
        prompt_version=row.prompt_version,
        cached=cached,
        rule_set_version=sim.rule_set_version,
        created_at=row.created_at,
    )
