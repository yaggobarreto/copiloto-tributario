# Validação contra a calculadora oficial (SPEC §19.3)

**Status: pendente.** Os 20 casos abaixo estão montados e calculados pelo tax-engine. Falta
lançar as mesmas entradas na calculadora oficial de CBS/IBS da Receita Federal, anotar os
resultados e a versão da calculadora, e registrar as diferenças. Até lá, o motor está validado só
pelos testes unitários, de propriedade e golden do próprio projeto.

## Por que ainda não foi feito

- O conjunto de regras empacotado (`example_2027`) é **EXEMPLO**. As alíquotas da fase de teste
  de 2026 (CBS 0,9% e IBS 0,1%) seguem a lei, mas as de 2027, as reduções (`cClassTrib` 200000) e a
  isenção (`cClassTrib` 400000) são fictícias. Comparar esses casos com a calculadora oficial mede
  diferenças de regra, não do motor.
- A comparação é manual (formulário web) e precisa de uma pessoa para registrar data e versão da
  calculadora.

## Como executar

1. Publicar um conjunto de regras oficial (`POST /admin/rule-sets` + publish) com as alíquotas e
   classificações vigentes; trocar `RULE_SET_VERSION` para ele.
2. Ajustar `CASES` em `scripts/validation_cases.py` para usar o novo conjunto e `cClassTrib` reais
   (por exemplo, um item com redução de 60% e um com alíquota zero).
3. Rodar `uv run python scripts/validation_cases.py` e colar a tabela abaixo.
4. Lançar cada linha na calculadora oficial e preencher as colunas "Oficial".
5. Para cada diferença: corrigir a regra, corrigir o motor (com teste golden novo) ou registrar o
   motivo (por exemplo, arredondamento diferente). Casos validados viram testes golden em
   `packages/tax-engine/tests/golden/`.

Pontos a confirmar na comparação: modo de arredondamento (o motor usa `ROUND_HALF_EVEN` com 2
casas, configurável pela regra `ROUNDING`), arredondamento separado de IBS UF e IBS municipal, e
divisão do IBS de 2026 entre UF e município.

## Registro

- Data: —
- Calculadora oficial: — (versão / data de acesso)
- Conjunto de regras: 2027.01.0-example (EXEMPLO) · motor 0.1.0

| # | Data | Valor | Desconto | cClassTrib | Base | CBS | IBS UF | IBS mun. | Total | Oficial: CBS | Oficial: IBS | Diferença |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 10/03/2026 | 100.00 | 0 | 000001 | 100.00 | 0.90 | 0.10 | 0.00 | 1.00 | | | pendente |
| 2 | 10/03/2026 | 1234.56 | 0 | 000001 | 1234.56 | 11.11 | 1.23 | 0.00 | 12.34 | | | pendente |
| 3 | 10/03/2026 | 0.01 | 0 | 000001 | 0.01 | 0.00 | 0.00 | 0.00 | 0.00 | | | pendente |
| 4 | 10/03/2026 | 0.55 | 0 | 000001 | 0.55 | 0.00 | 0.00 | 0.00 | 0.00 | | | pendente |
| 5 | 10/03/2026 | 99999.99 | 0 | 000001 | 99999.99 | 900.00 | 100.00 | 0.00 | 1000.00 | | | pendente |
| 6 | 10/03/2026 | 1000.00 | 150.00 | 000001 | 850.00 | 7.65 | 0.85 | 0.00 | 8.50 | | | pendente |
| 7 | 10/03/2026 | 57.35 | 2.35 | 000001 | 55.00 | 0.50 | 0.06 | 0.00 | 0.56 | | | pendente |
| 8 | 10/03/2026 | 500.00 | 0 | 200000 | 500.00 | 1.80 | 0.20 | 0.00 | 2.00 | | | pendente |
| 9 | 10/03/2026 | 333.33 | 0 | 200000 | 333.33 | 1.20 | 0.13 | 0.00 | 1.33 | | | pendente |
| 10 | 10/03/2026 | 800.00 | 0 | 400000 | 800.00 | 0.00 | 0.00 | 0.00 | 0.00 | | | pendente |
| 11 | 31/12/2026 | 250.00 | 0 | 000001 | 250.00 | 2.25 | 0.25 | 0.00 | 2.50 | | | pendente |
| 12 | 15/06/2026 | 10.10 | 0.10 | 000001 | 10.00 | 0.09 | 0.01 | 0.00 | 0.10 | | | pendente |
| 13 | 01/01/2027 | 100.00 | 0 | 000001 | 100.00 | 8.80 | 0.10 | 0.00 | 8.90 | | | pendente |
| 14 | 01/01/2027 | 1234.56 | 0 | 000001 | 1234.56 | 108.64 | 1.23 | 0.00 | 109.87 | | | pendente |
| 15 | 01/01/2027 | 0.05 | 0 | 000001 | 0.05 | 0.00 | 0.00 | 0.00 | 0.00 | | | pendente |
| 16 | 01/01/2027 | 1000.00 | 150.00 | 000001 | 850.00 | 74.80 | 0.85 | 0.00 | 75.65 | | | pendente |
| 17 | 01/01/2027 | 500.00 | 0 | 200000 | 500.00 | 17.60 | 0.20 | 0.00 | 17.80 | | | pendente |
| 18 | 01/01/2027 | 333.33 | 0 | 200000 | 333.33 | 11.73 | 0.13 | 0.00 | 11.86 | | | pendente |
| 19 | 01/01/2027 | 800.00 | 0 | 400000 | 800.00 | 0.00 | 0.00 | 0.00 | 0.00 | | | pendente |
| 20 | 30/06/2027 | 45678.90 | 678.90 | 000001 | 45000.00 | 3960.00 | 45.00 | 0.00 | 4005.00 | | | pendente |

rule_set_version=2027.01.0-example engine_version=0.1.0
