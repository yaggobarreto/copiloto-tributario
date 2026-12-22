"""Interface pública do motor (SPEC §8.5). Funções puras: mesma entrada + regras = mesma saída."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date

from tax_engine.calculators import pricing as pricing_calc
from tax_engine.calculators import regime as regime_calc
from tax_engine.calculators.base import Calculation
from tax_engine.calculators.cbs_ibs import compute_item_tax
from tax_engine.errors import RuleSetError
from tax_engine.models import (
    CompanyProfile,
    ItemTaxResult,
    OperationItem,
    Period,
    PricingInput,
    PricingResult,
    RegimeComparison,
    TaxContext,
)
from tax_engine.money import round_rate
from tax_engine.rules.resolver import RuleResolver
from tax_engine.rules.schema import RuleSet
from tax_engine.version import ENGINE_VERSION


class Engine:
    def __init__(self, rule_set: RuleSet, *, allow_draft: bool = False) -> None:
        if not rule_set.is_published and not allow_draft:
            raise RuleSetError(
                f"conjunto {rule_set.version} está como '{rule_set.meta.status}'; "
                "apenas conjuntos publicados são usados (allow_draft=True para testes)"
            )
        self.rule_set = rule_set
        self.resolver = RuleResolver(rule_set)
        self.version = ENGINE_VERSION

    def _calc(self) -> Calculation:
        return Calculation(self.resolver, self.version)

    def calculate_item(
        self, item: OperationItem, reference_date: date, *, context: TaxContext | None = None
    ) -> ItemTaxResult:
        calc = self._calc()
        tax = compute_item_tax(calc, item, reference_date, context)
        r = tax.rates
        return ItemTaxResult(
            base=tax.base,
            exempt=r.exempt,
            reduction_pct=r.reduction,
            cbs_rate=r.cbs,
            ibs_state_rate=r.ibs_state,
            ibs_city_rate=r.ibs_city,
            cbs_effective_rate=round_rate(r.cbs_effective),
            ibs_effective_rate=round_rate(r.ibs_effective),
            cbs_amount=tax.cbs,
            ibs_state_amount=tax.ibs_state,
            ibs_city_amount=tax.ibs_city,
            ibs_amount=tax.ibs,
            total_tax=tax.total,
            **calc.meta(),
        )

    def compare_regimes(
        self,
        profile: CompanyProfile,
        period: Period,
        sales: Sequence[OperationItem],
        purchases: Sequence[OperationItem],
    ) -> RegimeComparison:
        calc = self._calc()
        values = regime_calc.compare_regimes(calc, profile, period, sales, purchases)
        return RegimeComparison(
            period=period,
            scenarios=values.scenarios,
            lowest_burden=values.lowest_burden,
            most_competitive=values.most_competitive,
            factors=values.factors,
            **calc.meta(),
        )

    def price_for_target_margin(self, data: PricingInput) -> PricingResult:
        calc = self._calc()
        values = pricing_calc.price_for_target_margin(calc, data)
        return PricingResult(**asdict(values), **calc.meta())

    def margin_at_price(self, data: PricingInput) -> PricingResult:
        calc = self._calc()
        values = pricing_calc.margin_at_price(calc, data)
        return PricingResult(**asdict(values), **calc.meta())
