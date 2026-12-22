import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RegimeRequest(BaseModel):
    period_start: date
    period_end: date
    projection_date: date | None = None
    """Se informada, as notas do período são recalculadas com as regras vigentes nesta data
    (ex.: 2027-01-01 para ver o efeito da alíquota cheia de CBS sobre a operação atual)."""

    @model_validator(mode="after")
    def _ordered(self) -> "RegimeRequest":
        if self.period_end < self.period_start:
            raise ValueError("fim do período anterior ao início")
        if (self.period_end - self.period_start).days > 366:
            raise ValueError("período máximo de 12 meses")
        return self


class PricingRequest(BaseModel):
    reference_date: date
    unit_cost: Decimal = Field(ge=0, max_digits=15, decimal_places=6)
    variable_expenses_pct: Decimal = Field(default=Decimal(0), ge=0, lt=1)
    target_margin_pct: Decimal | None = Field(default=None, lt=1, gt=-1)
    price: Decimal | None = Field(default=None, gt=0, max_digits=15, decimal_places=6)
    unit_credits: Decimal = Field(default=Decimal(0), ge=0)
    product_ref: str | None = Field(default=None, max_length=200)
    ncm: str | None = Field(default=None, max_length=8)
    nbs: str | None = Field(default=None, max_length=20)
    c_class_trib: str | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def _one_mode(self) -> "PricingRequest":
        if (self.target_margin_pct is None) == (self.price is None):
            raise ValueError("informe a margem desejada OU o preço de venda")
        return self


class PortfolioRequest(BaseModel):
    period_start: date
    period_end: date
    projection_date: date | None = None


class SimulationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    kind: str
    input: dict[str, Any]
    output: dict[str, Any]
    rule_set_version: str
    engine_version: str
    created_at: datetime


class SimulationListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    summary: dict[str, Any]
    rule_set_version: str
    engine_version: str
    created_at: datetime


class PortfolioRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    firm_id: uuid.UUID
    status: str
    input: dict[str, Any]
    total: int
    done: int
    failed: int
    result: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None


class ProductOut(BaseModel):
    description: str
    ncm: str | None
    nbs: str | None
    c_class_trib: str | None
    quantity: Decimal
    revenue: Decimal
    average_unit_price: Decimal


class CompanyOverview(BaseModel):
    period_start: date | None
    period_end: date | None
    documents: int
    revenue: Decimal
    purchases: Decimal
    highlighted_cbs_ibs: Decimal
    """CBS + IBS destacados nas notas de saída do período."""
    open_issues: dict[str, int]
    last_regime_simulation: SimulationListItem | None
    estimated_net_cbs_ibs: Decimal | None
    """Carga líquida estimada no cenário atual (última simulação de regime)."""
    current_scenario: str
    rule_set_version: str
