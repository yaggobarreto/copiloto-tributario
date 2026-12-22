"""Gera a tabela dos 20 casos de validação contra a calculadora oficial (SPEC §19.3).

Imprime em Markdown o resultado do tax-engine para cada entrada; as colunas da calculadora oficial
ficam para preenchimento manual em docs/rules/validation.md.
Uso: uv run python scripts/validation_cases.py
"""

from datetime import date
from decimal import Decimal

from tax_engine import Engine, OperationItem, RuleSet

D = Decimal
CASES: list[tuple[date, str, str, str | None]] = [
    # (data, valor bruto, desconto, cClassTrib)
    (date(2026, 3, 10), "100.00", "0", "000001"),
    (date(2026, 3, 10), "1234.56", "0", "000001"),
    (date(2026, 3, 10), "0.01", "0", "000001"),
    (date(2026, 3, 10), "0.55", "0", "000001"),
    (date(2026, 3, 10), "99999.99", "0", "000001"),
    (date(2026, 3, 10), "1000.00", "150.00", "000001"),
    (date(2026, 3, 10), "57.35", "2.35", "000001"),
    (date(2026, 3, 10), "500.00", "0", "200000"),
    (date(2026, 3, 10), "333.33", "0", "200000"),
    (date(2026, 3, 10), "800.00", "0", "400000"),
    (date(2026, 12, 31), "250.00", "0", "000001"),
    (date(2026, 6, 15), "10.10", "0.10", "000001"),
    (date(2027, 1, 1), "100.00", "0", "000001"),
    (date(2027, 1, 1), "1234.56", "0", "000001"),
    (date(2027, 1, 1), "0.05", "0", "000001"),
    (date(2027, 1, 1), "1000.00", "150.00", "000001"),
    (date(2027, 1, 1), "500.00", "0", "200000"),
    (date(2027, 1, 1), "333.33", "0", "200000"),
    (date(2027, 1, 1), "800.00", "0", "400000"),
    (date(2027, 6, 30), "45678.90", "678.90", "000001"),
]


def main() -> None:
    engine = Engine(RuleSet.from_seed("example_2027"))
    print(
        "| # | Data | Valor | Desconto | cClassTrib | Base | CBS | IBS UF | IBS mun. | Total "
        "| Oficial: CBS | Oficial: IBS | Diferença |"
    )
    print("|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for i, (day, gross, discount, cct) in enumerate(CASES, 1):
        item = OperationItem(gross_amount=D(gross), discount_amount=D(discount), c_class_trib=cct)
        r = engine.calculate_item(item, day)
        print(
            f"| {i} | {day:%d/%m/%Y} | {gross} | {discount} | {cct} | {r.base} | {r.cbs_amount} "
            f"| {r.ibs_state_amount} | {r.ibs_city_amount} | {r.total_tax} | | | pendente |"
        )
    print(f"\nrule_set_version={engine.rule_set.version} engine_version={r.engine_version}")


if __name__ == "__main__":
    main()
