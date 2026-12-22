# ADR-009: Dados sintéticos em desenvolvimento e demo

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

Notas fiscais reais contêm dados de terceiros; tratá-las exige base legal (LGPD). O repositório é público.

## Decisão

Desenvolvimento, testes e demo usam apenas dados gerados por `tools/synthetic-data` (CNPJs e chaves válidos matematicamente, `is_synthetic = true`).

## Consequências

Repositório público sem risco de vazamento. O gerador precisa ser realista o bastante para exercitar validações e simulações.
