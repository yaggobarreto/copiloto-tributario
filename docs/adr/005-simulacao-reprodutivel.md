# ADR-005: Toda simulação grava entrada, saída e versões

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

É necessário explicar e reproduzir resultados meses depois (auditoria, proteção jurídica).

## Decisão

A tabela `simulation` grava `input`, `output`, `rule_set_version`, `engine_version` e o `trace` das regras aplicadas. Toda simulação gera registro em `audit_log`.

## Consequências

Reprodutibilidade total. Custo de armazenamento aceitável (JSONB).
