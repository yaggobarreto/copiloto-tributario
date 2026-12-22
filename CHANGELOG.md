# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

### Etapa 0 — Fundação
- Monorepo com a estrutura da SPEC §6, gerenciado como workspace uv (ADR-010).
- `packages/tax-engine` (esqueleto, teste que proíbe `float`) e `apps/api` (FastAPI com `/api/v1/health`).
- `ruff`, `mypy --strict` e `pytest` configurados na raiz.
- `docker-compose.yml` com PostgreSQL 16 e Redis 7; usuário de banco da aplicação sem `BYPASSRLS`
  e separado do dono das tabelas.
- CI no GitHub Actions (lint, formatação, tipos, testes, cobertura ≥ 90% no tax-engine).
- ADRs 001 a 010.
