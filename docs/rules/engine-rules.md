# Catálogo de regras do tax-engine

Regras são dados (`tax_rule`) agrupados em conjuntos versionados (`tax_rule_set`). Seeds em
`packages/tax-engine/src/tax_engine/rules/seeds/`. **O seed `example_2027` é EXEMPLO**: valores
fictícios, para desenvolvimento.

## Códigos usados pelo motor

| Código | Tipo (`kind`) | Parâmetros | Obrigatória? | Usada em |
|---|---|---|---|---|
| `CBS_STANDARD_RATE` | `rate` | `rate` (0–1) | sim (salvo isenção) | item, regime, preço |
| `IBS_STATE_RATE` | `rate` | `rate` (0–1) | sim (salvo isenção) | item, regime, preço |
| `IBS_CITY_RATE` | `rate` | `rate` (0–1) | sim (salvo isenção) | item, regime, preço |
| qualquer código | `reduction` | `reduction_pct` (0–1) | não | aplica a mais específica |
| qualquer código | `exemption` | livre (ex.: `reason`) | não | zera CBS e IBS do item |
| `SIMPLES_CBS_IBS_RATE` | `regime_param` | `cbs_rate`, `ibs_rate` (sobre a receita) | sim, para empresa do Simples | regime (cenário `simples_padrao`) |
| `PURCHASE_CREDIT` | `credit_policy` | `credit_pct` (0–1) | sim, para compra com regime do fornecedor | regime (créditos) |
| `ROUNDING` | `regime_param` | `mode` (`ROUND_HALF_EVEN`...), `places` (0–6) | não (padrão HALF_EVEN, 2 casas) | todos |
| `PRICING_TAX_MODE` | `regime_param` | `mode` (`por_fora` \| `por_dentro`) | sim | preço |

## Critérios

`ncm_prefixes` (prefixo), `nbs_codes`, `c_class_trib`, `regimes`, `states`, `sector_profiles`.
Todos os critérios preenchidos precisam casar. Em `PURCHASE_CREDIT`, `regimes` se refere à **opção
de CBS/IBS do fornecedor** (`simples_padrao`, `simples_hibrido`, `regular`); nas demais regras, ao
regime da empresa (`simples`, `presumido`, `real`).

## Resolução (SPEC §8.4)

Vigência → critérios → mais específica → maior `priority` → `valid_from` mais recente →
código/ordem no arquivo. Regra obrigatória ausente gera `MissingRuleError`.

## Decisões de cálculo

- IBS da UF e do município são arredondados separadamente (como `vIBSUF` e `vIBSMun` na NF-e).
- Comparação de regimes: `simples_hibrido` e `regular` têm a mesma carga de CBS/IBS. Eles diferem
  em tributos fora do escopo (IRPJ, CSLL, contribuição previdenciária), e o resultado avisa isso.
- Compra sem regime do fornecedor informado não gera crédito, e o resultado traz um aviso.
- Crédito transferido ao cliente B2B no `simples_padrao` = CBS/IBS recolhidos no Simples sobre a
  venda; nos demais cenários = tributo destacado integral.
- Margem e despesas variáveis são percentuais sobre o preço **sem** tributo.

## Pendente

- Validar contra a calculadora oficial de CBS/IBS da Receita (SPEC §19.3), com pelo menos 20 casos,
  em `docs/rules/validation.md` (Etapa 8).
