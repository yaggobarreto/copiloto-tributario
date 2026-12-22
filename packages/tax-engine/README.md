# tax-engine

Biblioteca Python pura e determinística para cálculo de CBS/IBS, com regras tributárias
tratadas como dados versionados com vigência. Não depende de banco de dados nem de rede.

> Regras de exemplo; não usar para apuração real. O conjunto `example_2027` tem valores fictícios.

- Valores sempre em `Decimal`; arredondamento definido por regra (`ROUNDING`).
- Regras com vigência, critérios (NCM, NBS, `cClassTrib`, regime, UF, setor) e prioridade.
- Cada resultado traz `rule_set_version`, `engine_version` e o `trace` das regras aplicadas.
- Cálculo por item, comparação de regimes (Simples no DAS, Simples híbrido, regular) e preço/margem.

## Uso

```python
from datetime import date
from decimal import Decimal

from tax_engine import Engine, OperationItem, RuleSet

engine = Engine(RuleSet.from_seed("example_2027"))
item = OperationItem(description="Serviço", gross_amount=Decimal("1000.00"))
result = engine.calculate_item(item, date(2027, 1, 1))

print(result.cbs_amount, result.ibs_amount, result.total_tax)  # 88.00 1.00 89.00
print(result.rule_set_version, result.engine_version)
```

Conjuntos de regras próprios podem vir de YAML (`YamlDirectoryRuleRepository`) ou de dicionários
(`RuleSet.from_dict`). O formato das regras e a ordem de resolução estão em
[docs/rules/engine-rules.md](../../docs/rules/engine-rules.md) e na
[especificação, §8](../../docs/SPEC.md).

## Testes

```bash
uv run pytest packages/tax-engine/tests --cov=tax_engine
```

Unitários, de propriedade (Hypothesis) e golden (`tests/golden/*.yaml`). Cobertura de 99%.

## Licença

Apache-2.0. Veja [LICENSE](LICENSE).
