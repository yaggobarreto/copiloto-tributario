# ADR-003: Regras tributárias como dados versionados com vigência

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A legislação da reforma tributária muda com frequência e ainda está em regulamentação.

## Decisão

Alíquotas, reduções, isenções e parâmetros de regime são registros (`tax_rule`) agrupados em conjuntos versionados (`tax_rule_set`), com `valid_from`/`valid_to`, critérios e prioridade. Conjuntos publicados são imutáveis; corrigir = publicar nova versão.

## Consequências

Mudança de regra não exige deploy. Qualquer cálculo passado pode ser reproduzido. Exige um resolver bem testado e tela de administração de regras.
