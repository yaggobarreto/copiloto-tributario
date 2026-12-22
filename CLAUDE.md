# Immanu'AI (repositório copiloto-tributario) — instruções para o agente

Especificação completa: docs/SPEC.md (leia antes de qualquer tarefa).

Regras inegociáveis:
1. O LLM nunca calcula imposto. Cálculos só no packages/tax-engine.
2. Nenhuma alíquota fixa no código: regras são dados versionados com vigência.
3. Decimal sempre; float proibido em valores monetários.
4. Toda tabela de negócio tem company_id e RLS. Nunca desativar.
5. Somente dados sintéticos no repositório, testes e demo.
6. Toda simulação grava input, output, rule_set_version e engine_version.
7. Siga o roteiro em docs/SPEC.md §20, uma etapa por vez, cumprindo os critérios de aceite.
8. Código em inglês; textos de interface em português do Brasil.
9. Antes de desviar da especificação, explique e registre um ADR (docs/adr/).

Ferramentas: workspace uv (ADR-010). Python 3.12.

Comandos:
- Instalar: uv sync --all-packages
- Subir ambiente: docker compose up -d
- Testes: uv run pytest
- Lint e tipos: uv run ruff check . && uv run ruff format --check . && uv run mypy
- Gerar demo: uv run python scripts/seed_demo.py (Etapa 4+)

Estado atual: Etapas 0 a 8 concluídas (ver CHANGELOG.md). Pendências externas: demo pública (VM), PyPI, vídeo, validação na calculadora oficial (docs/rules/validation.md).
Pilha completa (PDF funciona só aqui no Windows): docker compose -f docker-compose.prod.yml --env-file .env.stack up -d --build
  e depois: docker compose -f docker-compose.prod.yml --env-file .env.stack exec api python scripts/seed_demo.py (site em http://localhost:8088)
Operação, deploy e backup: docs/operations.md
Frontend: cd apps/web && npm install && npm run dev (Vite 5173, proxy /api para a API em 8010).
API local: uv run uvicorn app.main:app --app-dir apps/api/src --port 8010
Worker: PYTHONPATH=apps/api/src uv run arq app.workers.main.WorkerSettings
Mudou schema da API: uv run python scripts/export_openapi.py && (cd apps/web && npm run gen:api)
Testes da API precisam do Postgres do docker compose (porta 5434); criam o banco copiloto_test.
Regras do motor: docs/rules/engine-rules.md. Marca: docs/brand/ (Immanu'AI).
- Gerar notas sintéticas: uv run python -m synthetic_data generate-portfolio --companies 25 --seed 7 --out ./data/demo
