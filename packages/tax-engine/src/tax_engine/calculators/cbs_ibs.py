"""CBS/IBS por item (SPEC §8.6).

    base          = valor bruto - descontos
    cbs           = arredondar(base × aliquota_cbs × (1 - reducao))
    ibs_uf        = arredondar(base × aliquota_ibs_uf × (1 - reducao))
    ibs_municipio = arredondar(base × aliquota_ibs_mun × (1 - reducao))

IBS da UF e do município são arredondados separadamente, como nos campos vIBSUF e vIBSMun
da NF-e. Item com regra de isenção aplicável tem todos os tributos zerados.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from tax_engine.calculators.base import Calculation, fraction
from tax_engine.models import OperationItem, TaxContext
from tax_engine.money import ONE, ZERO
from tax_engine.rules.schema import RuleContext

CBS_RATE = "CBS_STANDARD_RATE"
IBS_STATE_RATE = "IBS_STATE_RATE"
IBS_CITY_RATE = "IBS_CITY_RATE"


@dataclass(frozen=True)
class Rates:
    exempt: bool
    reduction: Decimal
    cbs: Decimal
    ibs_state: Decimal
    ibs_city: Decimal

    @property
    def factor(self) -> Decimal:
        return ONE - self.reduction

    @property
    def cbs_effective(self) -> Decimal:
        return self.cbs * self.factor

    @property
    def ibs_effective(self) -> Decimal:
        return (self.ibs_state + self.ibs_city) * self.factor

    @property
    def total_effective(self) -> Decimal:
        return self.cbs_effective + self.ibs_effective


@dataclass(frozen=True)
class ItemTax:
    base: Decimal
    rates: Rates
    cbs: Decimal
    ibs_state: Decimal
    ibs_city: Decimal

    @property
    def ibs(self) -> Decimal:
        return self.ibs_state + self.ibs_city

    @property
    def total(self) -> Decimal:
        return self.cbs + self.ibs


def resolve_rates(calc: Calculation, on: date, ctx: RuleContext) -> Rates:
    exemption = calc.resolver.find_kind("exemption", on, ctx)
    if exemption is not None:
        calc.use(exemption)
        return Rates(exempt=True, reduction=ZERO, cbs=ZERO, ibs_state=ZERO, ibs_city=ZERO)
    cbs = fraction(calc.require(CBS_RATE, on, ctx), "rate")
    ibs_state = fraction(calc.require(IBS_STATE_RATE, on, ctx), "rate")
    ibs_city = fraction(calc.require(IBS_CITY_RATE, on, ctx), "rate")
    reduction = ZERO
    reduction_rule = calc.resolver.find_kind("reduction", on, ctx)
    if reduction_rule is not None:
        reduction = fraction(calc.use(reduction_rule), "reduction_pct")
    return Rates(False, reduction, cbs, ibs_state, ibs_city)


def compute_item_tax(
    calc: Calculation, item: OperationItem, on: date, context: TaxContext | None
) -> ItemTax:
    ctx = item.rule_context(context)
    rates = resolve_rates(calc, on, ctx)
    rounding = calc.rounding(on, ctx)
    base = item.base
    return ItemTax(
        base=base,
        rates=rates,
        cbs=rounding(base * rates.cbs * rates.factor),
        ibs_state=rounding(base * rates.ibs_state * rates.factor),
        ibs_city=rounding(base * rates.ibs_city * rates.factor),
    )
