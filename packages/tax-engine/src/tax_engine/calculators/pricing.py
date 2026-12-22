"""Preço para margem desejada e margem a um preço (SPEC §8.6).

    custo_liquido     = custo_unitario - creditos_unitarios
    preco_sem_tributo = custo_liquido / (1 - despesas_variaveis_pct - margem_desejada_pct)
    por_fora:   preco_final = preco_sem_tributo × (1 + t)
    por_dentro: preco_final = preco_sem_tributo / (1 - t)

`t` é a alíquota efetiva total (CBS + IBS, já com redução) resolvida pelas regras. O modo vem
da regra PRICING_TAX_MODE (parâmetro `mode`), nunca de constante no código. Margem e
despesas variáveis são percentuais sobre o preço sem tributo.
"""

from dataclasses import dataclass
from decimal import Decimal

from tax_engine.calculators.base import Calculation
from tax_engine.calculators.cbs_ibs import resolve_rates
from tax_engine.errors import InvalidInputError, RuleSetError
from tax_engine.models import PricingInput, PricingTaxMode
from tax_engine.money import ONE, ZERO, round_money, round_rate

PRICING_TAX_MODE = "PRICING_TAX_MODE"
_MODES: tuple[PricingTaxMode, ...] = ("por_fora", "por_dentro")


@dataclass(frozen=True)
class PricingValues:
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


def _tax_setup(calc: Calculation, data: PricingInput) -> tuple[PricingTaxMode, Decimal]:
    ctx = data.as_item().rule_context(data.context)
    rates = resolve_rates(calc, data.reference_date, ctx)
    rule = calc.require(PRICING_TAX_MODE, data.reference_date, ctx)
    mode = rule.text("mode")
    if mode not in _MODES:
        raise RuleSetError(
            f"regra {rule.code}: modo inválido '{mode}' (use por_fora ou por_dentro)"
        )
    rate = rates.total_effective
    if mode == "por_dentro" and rate >= ONE:
        raise RuleSetError("alíquota efetiva >= 100% não admite cálculo por dentro")
    return mode, rate


def _net_cost(data: PricingInput) -> Decimal:
    net = data.unit_cost - data.unit_credits
    if net < 0:
        raise InvalidInputError("créditos unitários maiores que o custo unitário")
    return net


def _values(
    data: PricingInput,
    mode: PricingTaxMode,
    rate: Decimal,
    net_cost: Decimal,
    price_without_tax: Decimal,
    final_price: Decimal,
) -> PricingValues:
    variable = price_without_tax * data.variable_expenses_pct
    margin = price_without_tax - net_cost - variable
    return PricingValues(
        mode=mode,
        effective_tax_rate=round_rate(rate),
        unit_cost=data.unit_cost,
        unit_credits=data.unit_credits,
        net_cost=round_money(net_cost),
        variable_expenses_pct=data.variable_expenses_pct,
        price_without_tax=round_money(price_without_tax),
        final_price=round_money(final_price),
        tax_amount=round_money(final_price - price_without_tax),
        variable_expenses_amount=round_money(variable),
        margin_amount=round_money(margin),
        margin_pct=round_rate(margin / price_without_tax) if price_without_tax else ZERO,
    )


def price_for_target_margin(calc: Calculation, data: PricingInput) -> PricingValues:
    if data.target_margin_pct is None:
        raise InvalidInputError("target_margin_pct é obrigatório para calcular o preço")
    denominator = ONE - data.variable_expenses_pct - data.target_margin_pct
    if denominator <= 0:
        raise InvalidInputError("despesas variáveis + margem desejada devem somar menos de 100%")
    mode, rate = _tax_setup(calc, data)
    net_cost = _net_cost(data)
    price_without_tax = net_cost / denominator
    final = (
        price_without_tax * (ONE + rate) if mode == "por_fora" else price_without_tax / (ONE - rate)
    )
    return _values(data, mode, rate, net_cost, price_without_tax, final)


def margin_at_price(calc: Calculation, data: PricingInput) -> PricingValues:
    if data.price is None:
        raise InvalidInputError("price é obrigatório para calcular a margem")
    mode, rate = _tax_setup(calc, data)
    net_cost = _net_cost(data)
    price_without_tax = (
        data.price / (ONE + rate) if mode == "por_fora" else data.price * (ONE - rate)
    )
    return _values(data, mode, rate, net_cost, price_without_tax, data.price)
