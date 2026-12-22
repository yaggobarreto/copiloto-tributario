"""Texto padrão, sem IA: usado sem chave de API, acima do limite de custo ou se a IA falhar.

Só usa valores dos fatos, então passa no verificador de números por construção.
"""

from typing import Any


def _regime(f: dict[str, Any]) -> str:
    current = next(
        (c for c in f["cenarios"] if c["atual"]), f["cenarios"][0] if f["cenarios"] else None
    )
    lines = ["O que muda"]
    if current:
        lines.append(
            f"No cenário atual ({current['cenario']}), a carga líquida estimada de CBS e IBS é "
            f"{current['carga_liquida']}, o equivalente a {current['carga_sobre_receita']} da "
            f"receita de {current['receita']}."
        )
    others = [c for c in f["cenarios"] if not c["atual"]]
    for c in others:
        lines.append(f"No cenário {c['cenario']}, a carga seria {c['carga_liquida']}.")
    lines += [
        "",
        "Por que muda",
        "CBS e IBS são os novos tributos sobre o consumo. No regime regular, a empresa desconta "
        "créditos, que são os tributos já pagos nas compras; no Simples, recolhe uma parcela "
        "fixa e não desconta créditos.",
    ]
    if f.get("cenario_de_menor_carga"):
        lines.append(f"O cenário de menor carga nesta simulação é: {f['cenario_de_menor_carga']}.")
    if f.get("economia_possivel_sobre_carga_atual"):
        lines.append(
            "A diferença para o cenário de menor carga é de "
            f"{f['economia_possivel_sobre_carga_atual']} da carga atual."
        )
    lines += [
        "",
        "O que avaliar com seu contador",
        "Confirme se as notas do período representam bem a operação, como os clientes empresa "
        "usam o crédito que recebem e os efeitos em tributos fora desta simulação.",
    ]
    return "\n".join(lines)


def _pricing(f: dict[str, Any]) -> str:
    return "\n".join(
        [
            "O que muda",
            f"Com custo líquido de {f['custo_liquido']}, o preço final ficaria em "
            f"{f['preco_final']}, com {f['tributo_por_unidade']} de CBS e IBS por unidade "
            f"(alíquota de {f['aliquota_cbs_ibs']}, calculada {f['modo_do_tributo']}).",
            "",
            "Por que muda",
            "CBS e IBS incidem sobre o preço de venda; os créditos das compras reduzem o custo "
            f"líquido. A margem resultante é {f['margem']}, ou {f['margem_percentual']}.",
            "",
            "O que avaliar com seu contador",
            "Confira os créditos que você realmente pode tomar nas compras e se o preço "
            "continua competitivo para seus clientes.",
        ]
    )


def render(facts: dict[str, Any]) -> str:
    if facts.get("tipo") == "comparacao_de_regimes":
        return _regime(facts)
    return _pricing(facts)
