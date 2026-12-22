# ADR-007: Motor de regras como biblioteca independente e open source

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

O motor é o núcleo de valor técnico e precisa ser testado isoladamente.

## Decisão

`packages/tax-engine` é uma biblioteca Python pura, sem I/O e sem dependência de `apps/` ou de banco. Recebe dados e regras e devolve resultados com trace. Será publicada com licença Apache-2.0.

## Consequências

Testes rápidos e isolados; vitrine de portfólio. A API precisa converter modelos do banco para os tipos do motor.
