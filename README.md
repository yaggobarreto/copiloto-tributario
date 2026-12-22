# Copiloto Tributário

Plataforma SaaS para escritórios contábeis que processa as notas fiscais reais da carteira de
clientes e simula o impacto da reforma tributária do consumo (CBS/IBS): regime, margem, preço,
créditos e caixa, com relatórios white-label e explicações em linguagem simples.

> ⚠️ Projeto com dados sintéticos. Regras de exemplo; não usar para apuração real.

**Status:** em desenvolvimento, Etapa 0 (fundação). Roteiro em [docs/SPEC.md §20](docs/SPEC.md).

## Rodar localmente

```bash
cp .env.example .env
docker compose up -d          # PostgreSQL 16 + Redis 7
uv sync --all-packages && uv run pytest
```

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `packages/tax-engine` | Motor de regras tributárias (biblioteca pura, open source) |
| `apps/api` | API FastAPI (monolito modular) |
| `apps/web` | Frontend React (Etapa 6) |
| `tools/synthetic-data` | Gerador de empresas e notas sintéticas (Etapa 1) |
| `docs/adr` | Registros de decisão de arquitetura |

## Decisões de arquitetura

Ver [docs/adr/](docs/adr/).
