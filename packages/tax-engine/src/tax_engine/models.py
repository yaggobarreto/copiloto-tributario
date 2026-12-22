"""Tipos de domínio de entrada e saída do motor."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tax_engine.money import ONE, ZERO, StrictDecimal
from tax_engine.rules.schema import AppliedRule, RuleContext

Regime = Literal["simples", "presumido", "real"]
CbsIbsOption = Literal["simples_padrao", "simples_hibrido", "regular"]
Scenario = CbsIbsOption
PricingTaxMode = Literal["por_fora", "por_dentro"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ----- entradas ---------------------------------------------------------------


class TaxContext(_Frozen):
    """Contexto da empresa usado para casar critérios (regime, UF, setor)."""

    regime: Regime | None = None
    state: str | None = None
    sector_profile: str | None = None


class OperationItem(_Frozen):
    """Item de uma operação (venda ou compra)."""

    description: str = ""
    ncm: str | None = None
    nbs: str | None = None
    c_class_trib: str | None = None
    cfop: str | None = None
    quantity: StrictDecimal = ONE
    gross_amount: StrictDecimal = Field(ge=0)
    discount_amount: StrictDecimal = Field(default=ZERO, ge=0)
    issue_date: date | None = None
    counterparty_regime: CbsIbsOption | None = None
    """Opção de CBS/IBS da contraparte (fornecedor nas compras)."""
    counterparty_is_business: bool = False
    """Venda para empresa (cliente B2B, que pode tomar crédito)."""

    @model_validator(mode="after")
    def _discount_within_gross(self) -> "OperationItem":
        if self.discount_amount > self.gross_amount:
            raise ValueError("desconto maior que o valor bruto")
        return self

    @property
    def base(self) -> Decimal:
        return self.gross_amount - self.discount_amount

    def rule_context(self, context: TaxContext | None, regime: str | None = None) -> RuleContext:
        ctx = context or TaxContext()
        return RuleContext(
            ncm=self.ncm,
            nbs=self.nbs,
            c_class_trib=self.c_class_trib,
            regime=regime if regime is not None else ctx.regime,
            state=ctx.state,
            sector_profile=ctx.sector_profile,
        )


class CompanyProfile(_Frozen):
    regime: Regime
    state: str
    sector_profile: str | None = None
    cbs_ibs_option: CbsIbsOption | None = None

    def context(self) -> TaxContext:
        return TaxContext(regime=self.regime, state=self.state, sector_profile=self.sector_profile)


class Period(_Frozen):
    start: date
    end: date

    @model_validator(mode="after")
    def _ordered(self) -> "Period":
        if self.end < self.start:
            raise ValueError("fim do período anterior ao início")
        return self

    def contains(self, on: date) -> bool:
        return self.start <= on <= self.end


class PricingInput(_Frozen):
    reference_date: date
    unit_cost: StrictDecimal = Field(ge=0)
    variable_expenses_pct: StrictDecimal = Field(default=ZERO, ge=0, lt=1)
    target_margin_pct: StrictDecimal | None = Field(default=None, lt=1)
    price: StrictDecimal | None = Field(default=None, gt=0)
    unit_credits: StrictDecimal = Field(default=ZERO, ge=0)
    ncm: str | None = None
    nbs: str | None = None
    c_class_trib: str | None = None
    context: TaxContext | None = None

    def as_item(self) -> OperationItem:
        return OperationItem(
            ncm=self.ncm, nbs=self.nbs, c_class_trib=self.c_class_trib, gross_amount=ZERO
        )


# ----- saídas -----------------------------------------------------------------


class EngineResult(_Frozen):
    engine_version: str
    rule_set_version: str
    trace: list[AppliedRule]
    warnings: list[str] = Field(default_factory=list)


class ItemTaxResult(EngineResult):
    base: Decimal
    exempt: bool
    reduction_pct: Decimal
    cbs_rate: Decimal
    ibs_state_rate: Decimal
    ibs_city_rate: Decimal
    cbs_effective_rate: Decimal
    ibs_effective_rate: Decimal
    cbs_amount: Decimal
    ibs_state_amount: Decimal
    ibs_city_amount: Decimal
    ibs_amount: Decimal
    total_tax: Decimal


class ScenarioResult(_Frozen):
    scenario: Scenario
    revenue: Decimal
    purchases: Decimal
    debit_cbs: Decimal
    debit_ibs: Decimal
    credit_cbs: Decimal
    credit_ibs: Decimal
    net_cbs: Decimal
    net_ibs: Decimal
    net_total: Decimal
    effective_rate: Decimal
    """Carga líquida / receita."""
    b2b_revenue: Decimal
    b2b_credit_transferred: Decimal
    """Crédito que os clientes empresas podem tomar nas compras desta empresa."""
    b2b_credit_rate: Decimal
    """Crédito transferido / receita B2B (indicador de competitividade)."""


class Factor(_Frozen):
    code: str
    value: Decimal
    description: str


class RegimeComparison(EngineResult):
    period: Period
    scenarios: list[ScenarioResult]
    lowest_burden: Scenario
    most_competitive: Scenario | None
    factors: list[Factor]


class PricingResult(EngineResult):
    mode: PricingTaxMode
    effective_tax_rate: Decimal
    unit_cost: Decimal
    unit_credits: Decimal
    net_cost: Decimal
    variable_expenses_pct: Decimal
    price_without_tax: Decimal
    final_price: Decimal
    tax_amount: Decimal
    variable_expenses_amount: Decimal
    margin_amount: Decimal
    margin_pct: Decimal
