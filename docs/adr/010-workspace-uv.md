# ADR-010: Workspace uv para o monorepo Python

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC define dois pacotes Python (`packages/tax-engine` e `apps/api`) com `pyproject.toml` próprios, mas não define a ferramenta de gerenciamento de dependências.

## Decisão

Usar um workspace `uv` na raiz, com lockfile único (`uv.lock`). `apps/api` depende de `tax-engine` via `tool.uv.sources` (workspace). Configurações de `ruff`, `mypy` e `pytest` ficam no `pyproject.toml` da raiz. O `tax-engine` continua instalável isoladamente (`pip install -e packages/tax-engine`).

## Consequências

Instalação rápida e reproduzível, local e no CI. Contribuidores precisam do `uv` instalado.
