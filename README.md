# Immanu'AI

*Seu aliado na nova era.* Simulador da reforma tributária (CBS e IBS) para escritórios contábeis.

[![CI](https://github.com/yaggobarreto/copiloto-tributario/actions/workflows/ci.yml/badge.svg)](https://github.com/yaggobarreto/copiloto-tributario/actions/workflows/ci.yml)
![cobertura tax-engine 99%](https://img.shields.io/badge/cobertura%20tax--engine-99%25-brightgreen)
![cobertura API 94%](https://img.shields.io/badge/cobertura%20API-94%25-brightgreen)
![tax-engine Apache-2.0](https://img.shields.io/badge/tax--engine-Apache--2.0-blue)

**Escritórios contábeis vão precisar explicar a cada cliente quanto a reforma tributária (CBS e
IBS) muda o imposto, o preço e a margem. O Immanu'AI lê as notas fiscais da carteira,
simula os cenários com um motor de regras versionado e entrega a resposta em um relatório com a
marca do escritório.**

> ⚠️ **Projeto com dados sintéticos. Regras de exemplo; não usar para apuração real.**

Identidade visual: preto, amarelo e branco ([docs/brand](docs/brand/)). O nome do repositório (`copiloto-tributario`) vem do nome de trabalho do projeto.

![Fluxo da demo: carteira, empresa, nota, simulação de regime, preço, inconsistências e relatórios](docs/media/demo.gif)

## Demo

| | |
|---|---|
| Demo online | ainda não publicada: depende de uma VM e de um domínio ([como publicar](docs/operations.md#2-deploy-na-vm-oracle-cloud-always-free-ou-equivalente)) |
| Contador (escritório) | `demo@copiloto.dev` / `demo-copiloto`, ou o botão **Entrar na demo** |
| Empresária (uma empresa) | `empresario@copiloto.dev` / `demo-copiloto` |

A demo tem um escritório fictício com 25 empresas sintéticas (padarias, oficinas, clínicas,
distribuidoras e software houses) e cerca de 8 mil notas fiscais de 6 meses, com erros
intencionais para o validador encontrar.

## Rodar localmente em 3 comandos

Requer Docker. Sobe banco, fila, API, worker e site (Caddy) e popula a demo (cerca de 2 minutos):

```bash
cp .env.stack.example .env.stack        # troque os segredos de exemplo
docker compose -f docker-compose.prod.yml --env-file .env.stack up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.stack exec api python scripts/seed_demo.py
```

Abra <http://localhost:8088> e clique em **Entrar na demo**.

Para desenvolver (recarga automática), veja [Desenvolvimento](#desenvolvimento).

## O que faz

- **Carteira:** semáforo por empresa, ranking de impacto da simulação de toda a carteira (assíncrona).
- **Notas:** upload de XML ou ZIP (NF-e, NFC-e, NFS-e) com progresso do lote, idempotente pela
  chave de acesso, com parser seguro (sem XXE, sem path traversal, limites de tamanho).
- **Inconsistências:** 10 validações (VAL-001 a VAL-010), como alíquota de CBS divergente
  recalculada pelo motor e grupo IBS/CBS ausente.
- **Simulação de regime:** Simples com CBS/IBS no DAS, Simples híbrido e regime regular, com
  créditos, crédito repassado a clientes empresa e projeção das notas para as regras de 2027.
- **Preço e margem:** preço para uma margem desejada, ou margem a um preço, já com CBS/IBS e créditos.
- **Explicação por IA:** texto em linguagem simples gerado a partir dos números; um verificador
  confere cada número citado e, se falhar, entra um texto padrão.
- **Relatório PDF white-label:** logo e cor do escritório, comparação de regimes, preço, inconsistências,
  próximos passos, versões das regras e aviso legal.

## Arquitetura

```mermaid
flowchart LR
    U[Navegador<br/>React + TypeScript] -->|HTTPS| C[Caddy<br/>site estático + proxy /api]
    C --> A[API FastAPI<br/>monolito modular]
    A -->|RLS por empresa| P[(PostgreSQL 16)]
    A -->|tarefas| R[(Redis)]
    R --> W[Worker arq<br/>ingestão, carteira, PDF]
    W --> P
    A --> T[tax-engine<br/>regras versionadas]
    W --> T
    A -. números já calculados .-> L[Claude API<br/>explicação verificada]
    A --> S[(Storage local ou S3/R2<br/>XML e PDF)]
    W --> S
```

## Destaques técnicos

- **Monolito modular** (FastAPI): ingestão, validação, simulação, IA, relatórios e regras como
  módulos com fronteiras claras ([ADR-001](docs/adr/001-monolito-modular.md)).
- **Multi-tenant com Row-Level Security:** toda tabela de negócio tem `company_id` e política RLS
  forçada; a aplicação usa um usuário sem `BYPASSRLS`. Testes cobrem isolamento entre escritórios e
  entre empresas do mesmo escritório ([ADR-002](docs/adr/002-multi-tenancy-rls.md)).
- **Motor de regras versionado** (`packages/tax-engine`, Apache-2.0): biblioteca pura em `Decimal`,
  regras como dados com vigência, rastreabilidade de cada regra aplicada, testes de propriedade e
  golden. Toda simulação grava entrada, saída, `rule_set_version` e `engine_version`
  ([ADR-003](docs/adr/003-regras-como-dados.md), [ADR-005](docs/adr/005-simulacao-reprodutivel.md)).
- **IA que não calcula:** o modelo só reescreve números produzidos pelo motor; um verificador
  rejeita qualquer número que não esteja nos fatos, com cache, limite de tokens e texto padrão sem
  chave de API ([ADR-004](docs/adr/004-llm-nao-calcula.md), [ADR-013](docs/adr/013-simulacoes-e-ia.md)).
- **Dados sintéticos realistas:** gerador próprio de empresas e notas com o grupo IBS/CBS e erros
  injetados de propósito ([ADR-009](docs/adr/009-dados-sinteticos.md)).
- **Custo zero de infraestrutura:** uma VM gratuita com Docker Compose, Caddy com HTTPS automático,
  imagens no GHCR e modelo de IA mais barato ([ADR-008](docs/adr/008-infra-custo-zero.md),
  [ADR-015](docs/adr/015-relatorios-e-deploy.md)).

## Qualidade

| Verificação | Situação |
|---|---|
| tax-engine | 80 testes (unitários, propriedade com Hypothesis, golden), cobertura 99% |
| API | 63 testes de integração com PostgreSQL real, incluindo RLS e segurança, cobertura 94% |
| Gerador sintético | 33 testes |
| Frontend | tipos estritos, testes (Vitest), build de produção |
| Ponta a ponta | `apps/web/e2e/smoke.mjs`: login → carteira → upload → simulação → explicação → preço → PDF, sem erros no console |
| Estática | ruff, ruff format e mypy `--strict` |
| Validação contra a calculadora oficial | 20 casos montados, comparação **pendente** ([docs/rules/validation.md](docs/rules/validation.md)) |

## Desenvolvimento

```bash
cp .env.example .env
docker compose up -d                                     # PostgreSQL (porta 5434) e Redis
uv sync --all-packages --all-extras
uv run python scripts/seed_demo.py                       # demo no banco local
uv run uvicorn app.main:app --app-dir apps/api/src --port 8010
PYTHONPATH=apps/api/src uv run arq app.workers.main.WorkerSettings   # outro terminal
cd apps/web && npm install && npm run dev                # http://localhost:5173
```

Testes: `uv run pytest` · Lint e tipos: `uv run ruff check . && uv run ruff format --check . && uv run mypy`
· Frontend: `cd apps/web && npm run typecheck && npm test && npm run build`.
No Windows sem Docker, o PDF não é gerado (o WeasyPrint precisa de bibliotecas do sistema); use a
pilha Docker para testar relatórios.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `packages/tax-engine` | Motor de regras tributárias (biblioteca pura, Apache-2.0) |
| `apps/api` | API FastAPI e worker arq |
| `apps/web` | Frontend React + TypeScript (Vite, TanStack Query) |
| `tools/synthetic-data` | Gerador de empresas e notas sintéticas |
| `infra/` | Dockerfiles, Caddyfile e inicialização do PostgreSQL |
| `scripts/` | Demo, backup, restauração, contrato OpenAPI, casos de validação |
| `docs/` | [Especificação](docs/SPEC.md), [ADRs](docs/adr/), [operação](docs/operations.md), [regras do motor](docs/rules/engine-rules.md) |

## Licença

O motor de regras (`packages/tax-engine`) é distribuído sob a licença Apache-2.0
([LICENSE](packages/tax-engine/LICENSE)). O restante do repositório ainda não tem licença definida.
