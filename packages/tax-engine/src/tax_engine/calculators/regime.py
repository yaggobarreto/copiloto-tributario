"""Comparação de cenários de CBS/IBS para uma empresa em um período (SPEC §8.6).

Cenários:
- simples_padrao: CBS/IBS recolhidos dentro do Simples, sobre a receita, com a parcela
  definida pela regra SIMPLES_CBS_IBS_RATE. Não toma créditos nas compras. O crédito
  transferido ao cliente B2B é o valor recolhido no Simples sobre a venda.
- simples_hibrido e regular: débito pelas alíquotas padrão; crédito nas compras conforme a
  política PURCHASE_CREDIT (por opção de CBS/IBS do fornecedor); o cliente B2B toma crédito
  integral do tributo destacado.

Para uma empresa fora do Simples, apenas o cenário regular se aplica.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from tax_engine.calculators.base import Calculation, fraction
from tax_engine.calculators.cbs_ibs import ItemTax, compute_item_tax
from tax_engine.models import (
    CompanyProfile,
    Factor,
    OperationItem,
    Period,
    Scenario,
    ScenarioResult,
)
from tax_engine.money import ZERO, round_money, round_rate
from tax_engine.rules.schema import RuleContext

SIMPLES_RATE = "SIMPLES_CBS_IBS_RATE"
PURCHASE_CREDIT = "PURCHASE_CREDIT"
SCENARIO_ORDER: tuple[Scenario, ...] = ("simples_padrao", "simples_hibrido", "regular")


@dataclass(frozen=True)
class _Sale:
    item: OperationItem
    tax: ItemTax
    simples_cbs: Decimal
    simples_ibs: Decimal


@dataclass(frozen=True)
class _Purchase:
    item: OperationItem
    credit_cbs: Decimal
    credit_ibs: Decimal


@dataclass(frozen=True)
class ComparisonValues:
    scenarios: list[ScenarioResult]
    lowest_burden: Scenario
    most_competitive: Scenario | None
    factors: list[Factor]


def _dated(
    calc: Calculation, items: Sequence[OperationItem], period: Period, label: str
) -> list[tuple[OperationItem, date]]:
    kept: list[tuple[OperationItem, date]] = []
    outside = 0
    for item in items:
        if item.issue_date is None:
            calc.warn(f"{label}: itens sem data de emissão usaram a data de início do período")
            kept.append((item, period.start))
        elif period.contains(item.issue_date):
            kept.append((item, item.issue_date))
        else:
            outside += 1
    if outside:
        calc.warn(f"{label}: {outside} item(ns) fora do período foram desconsiderados")
    return kept


def _sales(
    calc: Calculation, profile: CompanyProfile, items: list[tuple[OperationItem, date]]
) -> list[_Sale]:
    context = profile.context()
    simples = profile.regime == "simples"
    result: list[_Sale] = []
    for item, on in items:
        tax = compute_item_tax(calc, item, on, context)
        simples_cbs = simples_ibs = ZERO
        if simples:
            ctx = item.rule_context(context)
            rule = calc.require(SIMPLES_RATE, on, ctx)
            rounding = calc.rounding(on, ctx)
            simples_cbs = rounding(item.base * fraction(rule, "cbs_rate"))
            simples_ibs = rounding(item.base * fraction(rule, "ibs_rate"))
        result.append(_Sale(item, tax, simples_cbs, simples_ibs))
    return result


def _purchases(
    calc: Calculation, profile: CompanyProfile, items: list[tuple[OperationItem, date]]
) -> list[_Purchase]:
    context = profile.context()
    result: list[_Purchase] = []
    unknown = 0
    for item, on in items:
        if item.counterparty_regime is None:
            unknown += 1
            result.append(_Purchase(item, ZERO, ZERO))
            continue
        tax = compute_item_tax(calc, item, on, context)
        ctx: RuleContext = item.rule_context(context, regime=item.counterparty_regime)
        credit_pct = fraction(calc.require(PURCHASE_CREDIT, on, ctx), "credit_pct")
        rounding = calc.rounding(on, ctx)
        result.append(
            _Purchase(item, rounding(tax.cbs * credit_pct), rounding(tax.ibs * credit_pct))
        )
    if unknown:
        calc.warn(
            f"{unknown} compra(s) sem regime do fornecedor: crédito não considerado nesses itens"
        )
    return result


def _total(values: Sequence[Decimal]) -> Decimal:
    return sum(values, ZERO)


def _scenario(scenario: Scenario, sales: list[_Sale], purchases: list[_Purchase]) -> ScenarioResult:
    revenue = _total([s.item.base for s in sales])
    purchases_total = _total([p.item.base for p in purchases])
    b2b = [s for s in sales if s.item.counterparty_is_business]
    b2b_revenue = _total([s.item.base for s in b2b])
    if scenario == "simples_padrao":
        debit_cbs = _total([s.simples_cbs for s in sales])
        debit_ibs = _total([s.simples_ibs for s in sales])
        credit_cbs = credit_ibs = ZERO
        transferred = _total([s.simples_cbs + s.simples_ibs for s in b2b])
    else:
        debit_cbs = _total([s.tax.cbs for s in sales])
        debit_ibs = _total([s.tax.ibs for s in sales])
        credit_cbs = _total([p.credit_cbs for p in purchases])
        credit_ibs = _total([p.credit_ibs for p in purchases])
        transferred = _total([s.tax.total for s in b2b])
    net_cbs, net_ibs = debit_cbs - credit_cbs, debit_ibs - credit_ibs
    net_total = net_cbs + net_ibs
    return ScenarioResult(
        scenario=scenario,
        revenue=round_money(revenue),
        purchases=round_money(purchases_total),
        debit_cbs=debit_cbs,
        debit_ibs=debit_ibs,
        credit_cbs=credit_cbs,
        credit_ibs=credit_ibs,
        net_cbs=net_cbs,
        net_ibs=net_ibs,
        net_total=net_total,
        effective_rate=round_rate(net_total / revenue) if revenue else ZERO,
        b2b_revenue=round_money(b2b_revenue),
        b2b_credit_transferred=transferred,
        b2b_credit_rate=round_rate(transferred / b2b_revenue) if b2b_revenue else ZERO,
    )


def _share(part: Decimal, whole: Decimal) -> Decimal:
    return round_rate(part / whole) if whole else ZERO


def compare_regimes(
    calc: Calculation,
    profile: CompanyProfile,
    period: Period,
    sales: Sequence[OperationItem],
    purchases: Sequence[OperationItem],
) -> ComparisonValues:
    sale_rows = _sales(calc, profile, _dated(calc, sales, period, "vendas"))
    purchase_rows = _purchases(calc, profile, _dated(calc, purchases, period, "compras"))

    if profile.regime == "simples":
        scenarios: tuple[Scenario, ...] = SCENARIO_ORDER
        calc.warn(
            "simples_hibrido e regular têm a mesma carga de CBS/IBS neste cálculo; "
            "diferem em tributos fora do escopo (IRPJ, CSLL, contribuição previdenciária)"
        )
    else:
        scenarios = ("regular",)
        calc.warn("empresa fora do Simples Nacional: apenas o cenário regular se aplica")

    results = [_scenario(s, sale_rows, purchase_rows) for s in scenarios]
    if not sale_rows:
        calc.warn("nenhuma venda no período: carga efetiva não calculada")

    lowest = min(results, key=lambda r: (r.net_total, SCENARIO_ORDER.index(r.scenario)))
    with_b2b = [r for r in results if r.b2b_revenue > 0]
    competitive = (
        max(with_b2b, key=lambda r: (r.b2b_credit_rate, -SCENARIO_ORDER.index(r.scenario)))
        if with_b2b
        else None
    )

    revenue = results[0].revenue
    purchases_total = results[0].purchases
    simples_purchases = _total(
        [p.item.base for p in purchase_rows if p.item.counterparty_regime == "simples_padrao"]
    )
    factors = [
        Factor(
            code="b2b_revenue_share",
            value=_share(results[0].b2b_revenue, revenue),
            description="Parcela da receita vendida para empresas (que aproveitam crédito)",
        ),
        Factor(
            code="purchases_to_revenue",
            value=_share(purchases_total, revenue),
            description="Compras em relação à receita (potencial de crédito)",
        ),
        Factor(
            code="simples_supplier_share",
            value=_share(simples_purchases, purchases_total),
            description="Parcela das compras feita de fornecedores do Simples (crédito menor)",
        ),
    ]
    return ComparisonValues(
        scenarios=results,
        lowest_burden=lowest.scenario,
        most_competitive=competitive.scenario if competitive else None,
        factors=factors,
    )
