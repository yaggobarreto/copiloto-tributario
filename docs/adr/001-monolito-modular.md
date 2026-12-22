# ADR-001: Monolito modular em FastAPI

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

Time pequeno, produto em validação. Microsserviços aumentariam custo operacional, latência entre serviços e complexidade de deploy.

## Decisão

A API é um único serviço FastAPI, organizado em módulos por domínio (`apps/api/src/app/modules/*`) com interfaces explícitas. Módulos não acessam tabelas de outros módulos diretamente; usam funções de serviço.

## Consequências

Deploy e observabilidade simples. Um módulo pode ser extraído depois, se necessário. Exige disciplina nas fronteiras entre módulos.
