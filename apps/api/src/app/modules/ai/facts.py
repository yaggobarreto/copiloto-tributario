"""Fatos enviados à IA: só números já calculados pelo motor, formatados em pt-BR.

Sem dados pessoais: nome fantasia, regime e setor da empresa; nada de CNPJ ou endereço.
"""

from decimal import Decimal
from typing import Any

from app.db.models import Company, Simulation
from app.modules.ai.numbers import brl, pct

SCENARIO_LABEL = {
    "simples_padrao": "Simples Nacional (CBS/IBS dentro do Simples)",
    "simples_hibrido": "Simples Nacional híbrido (CBS/IBS por fora)",
    "regular": "Regime regular de CBS/IBS",
}
REGIME_LABEL = {"simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}


def _d(value: Any) -> Decimal:
    return Decimal(str(value))


def _date_br(iso: str | None) -> str | None:
    if not iso:
        return None
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


def regime_facts(sim: Simulation, company: Company) -> dict[str, Any]:
    out = sim.output
    summary = out.get("summary", {})
    current = summary.get("current_scenario")
    scenarios = []
    for s in out.get("scenarios", []):
        scenarios.append(
            {
                "cenario": SCENARIO_LABEL.get(s["scenario"], s["scenario"]),
                "atual": s["scenario"] == current,
                "receita": brl(_d(s["revenue"])),
                "compras": brl(_d(s["purchases"])),
                "debitos_cbs_ibs": brl(_d(s["debit_cbs"]) + _d(s["debit_ibs"])),
                "creditos_cbs_ibs": brl(_d(s["credit_cbs"]) + _d(s["credit_ibs"])),
                "carga_liquida": brl(_d(s["net_total"])),
                "carga_sobre_receita": pct(_d(s["effective_rate"])),
                "credito_repassado_a_clientes_empresa": brl(_d(s["b2b_credit_transferred"])),
            }
        )
    variation = summary.get("estimated_variation_pct")
    return {
        "tipo": "comparacao_de_regimes",
        "empresa": {
            "nome": company.trade_name or company.legal_name,
            "regime_atual": REGIME_LABEL.get(company.tax_regime, company.tax_regime),
            "setor": company.sector_profile,
        },
        "periodo": {
            "inicio": _date_br(sim.input.get("period_start")),
            "fim": _date_br(sim.input.get("period_end")),
            "regras_aplicadas_de": _date_br(sim.input.get("projection_date")),
        },
        "cenarios": scenarios,
        "cenario_de_menor_carga": SCENARIO_LABEL.get(out.get("lowest_burden", "")),
        "cenario_mais_competitivo_para_clientes_empresa": SCENARIO_LABEL.get(
            out.get("most_competitive") or ""
        ),
        "economia_possivel_sobre_carga_atual": pct(_d(variation)) if variation else None,
        "avisos": out.get("warnings", []),
        "versao_das_regras": sim.rule_set_version,
    }


def pricing_facts(sim: Simulation, company: Company) -> dict[str, Any]:
    o = sim.output
    return {
        "tipo": "preco_e_margem",
        "empresa": {
            "nome": company.trade_name or company.legal_name,
            "regime_atual": REGIME_LABEL.get(company.tax_regime, company.tax_regime),
        },
        "produto": o.get("product_ref"),
        "custo_unitario": brl(_d(o["unit_cost"])),
        "creditos_unitarios": brl(_d(o["unit_credits"])),
        "custo_liquido": brl(_d(o["net_cost"])),
        "despesas_variaveis": pct(_d(o["variable_expenses_pct"])),
        "preco_sem_tributo": brl(_d(o["price_without_tax"])),
        "aliquota_cbs_ibs": pct(_d(o["effective_tax_rate"])),
        "tributo_por_unidade": brl(_d(o["tax_amount"])),
        "preco_final": brl(_d(o["final_price"])),
        "margem": brl(_d(o["margin_amount"])),
        "margem_percentual": pct(_d(o["margin_pct"])),
        "modo_do_tributo": "por fora" if o.get("mode") == "por_fora" else "por dentro",
        "avisos": o.get("warnings", []),
        "versao_das_regras": sim.rule_set_version,
    }


def facts_for(sim: Simulation, company: Company) -> dict[str, Any]:
    if sim.kind == "regime":
        return regime_facts(sim, company)
    return pricing_facts(sim, company)
