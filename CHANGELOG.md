# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

### Marca
- O produto passa a se chamar Immanu'AI nas telas, no título do site, na documentação da API, no
  README e no relatório PDF (ADR-016). Identificadores internos mantêm `copiloto`.

### Etapa 8 — Portfólio
- README de vitrine: problema e solução, GIF do fluxo, credenciais da demo, 3 comandos para rodar,
  diagrama de arquitetura, destaques técnicos, qualidade e links para ADRs e operação.
- `packages/tax-engine` pronto para publicação: licença Apache-2.0, README com exemplo de uso,
  pacote gerado com `uv build --package tax-engine`.
- Validação contra a calculadora oficial: 20 casos calculados pelo motor
  (`scripts/validation_cases.py`) em `docs/rules/validation.md`; a comparação manual está pendente.
- Pendências que dependem de contas externas: demo pública (VM e domínio), publicação no PyPI e
  vídeo de 2 minutos.

### Etapa 7 — Relatórios, deploy e observabilidade
- Relatório PDF white-label (Jinja2 + WeasyPrint) gerado no worker: capa com logo e cor do
  escritório, resumo executivo (IA verificada ou texto padrão), comparação de regimes com gráfico e
  tabela, preço e margem dos principais produtos, inconsistências, próximos passos e rodapé técnico
  com versões e aviso legal obrigatório.
- Endpoints `POST /companies/{id}/reports`, `GET /companies/{id}/reports`, `GET /reports/{id}`
  (URL assinada de 5 minutos, auditada) e `GET /files/{token}`. Tela de relatórios no frontend.
- Imagens Docker da API/worker e do frontend (Caddy com HTTPS automático, CSP e cabeçalhos de
  segurança), `docker-compose.prod.yml` com migração automática e `.env.stack.example`.
- `deploy.yml`: imagens no GHCR após o CI verde e deploy por SSH quando a VM estiver configurada.
- Sentry também no worker; `scripts/backup.sh` (banco + storage, retenção de 14 dias, cópia no
  S3/R2) e `scripts/restore.sh` (teste em banco temporário ou restauração real).
- Demo com logotipo fictício do escritório. Teste de ponta a ponta cobre a geração e o download do
  PDF na pilha Docker.
- Restauração testada e documentada em `docs/operations.md`. Decisões no ADR-015.

### Etapa 6 — Frontend
- App React 19 + TypeScript + Vite em `apps/web` com identidade Immanu'AI (preto, amarelo e
  branco), textos em português e cliente tipado gerado do OpenAPI (`openapi-fetch`).
- Telas: login (com acesso à demo), carteira (indicadores, ranking da simulação de carteira,
  busca e semáforo), empresa (visão geral, notas com upload e progresso do lote, detalhe da nota,
  inconsistências com resumo e resolução, simulação de regime com gráfico e tabela, preço e
  margem, explicação por IA) e configurações do escritório.
- `scripts/seed_demo.py`: gera a demo com 25 empresas sintéticas, usuários
  `demo@copiloto.dev` e `empresario@copiloto.dev` e simulação de carteira (`--reset` limpa).
- Produtos agrupados por descrição, NCM e NBS (sem repetir item com classificação diferente).
- CI: job do frontend (tipos, testes, build) e conferência do contrato OpenAPI gerado.
- Teste de ponta a ponta `apps/web/e2e/smoke.mjs` (Chrome local, falha com erro no console).
- Decisões registradas no ADR-014.

### Etapa 5 — Simulações e IA
- Simulação de regime (com projeção opcional para as regras de outra data), preço/margem
  (margem desejada → preço, ou preço → margem) e carteira assíncrona com progresso e ranking.
- Toda simulação grava entrada completa, saída com `trace`, `rule_set_version`,
  `engine_version` e registro em `audit_log`.
- Endpoints de visão geral da empresa e produtos mais vendidos (base da simulação de preço).
- Conjuntos de regras: ativo (banco ou seed), administração (listar, importar seed, criar
  rascunho, publicar) restrita ao administrador da plataforma.
- Explicação por IA (`POST /simulations/{id}/explanation`) com SDK `anthropic`, prompt
  versionado, fatos formatados sem dados pessoais, cache por `cache_key`, limites mensais de
  tokens, verificador de números com uma nova tentativa e texto padrão sem `AI_API_KEY`.
- Interfaces das ferramentas do futuro agente (SPEC §13.4) em `modules/ai/tools.py`.
- Decisões registradas no ADR-013.

### Etapa 4 — Ingestão e validação
- Abstração de storage (`local` e S3/R2 via boto3) com links de download assinados (HMAC).
- Upload de XML/ZIP em `POST /companies/{id}/documents/upload` (202 + lote), com limites de
  tamanho, quantidade de arquivos e tamanho descompactado, e bloqueio de path traversal.
- Fila arq (worker `app.workers.main.WorkerSettings`) e modo `TASKS_INLINE` para testes.
- Parser seguro (sem entidades, sem rede, DOCTYPE recusado) e mapeamentos por layout:
  NF-e/NFC-e 4.00 com grupo IBSCBS e NFS-e simplificada.
- Idempotência por `(company_id, access_key)`, direção pela posição do CNPJ da empresa,
  transação por arquivo, status `pending/processing/done/partial/failed`.
- Catálogo VAL-001 a VAL-010 com classes registradas; VAL-004/005 recalculam com o tax-engine.
- Endpoints de lotes, notas (filtros + cursor), detalhe da nota, inconsistências (lista, resumo
  por código, mudança de status com auditoria) e catálogo de validações.
- Testes: 5 perfis sintéticos importados com todos os erros intencionais detectados e sem falsos
  positivos, reenvio sem duplicatas, XXE, entidades, ZIP bomb, path traversal, isolamento.
- Decisões registradas no ADR-012.

### Etapa 3 — Banco, autenticação e multi-tenancy
- Migração Alembic `0001` com o esquema da SPEC §7.2 (+ extensões do ADR-011), índices, RLS
  (`ENABLE` + `FORCE`) em todas as tabelas de negócio e permissões do usuário `app_user`.
- Contexto de RLS por requisição (`app.user_id`, `app.firm_ids`, `app.company_ids`) calculado a
  partir dos vínculos; empresa fora do escopo responde 404.
- Autenticação: Argon2id, JWT de 15 min, refresh rotativo com detecção de reuso, logout, bloqueio
  progressivo, limite por IP, auditoria de login.
- Endpoints `/auth/*`, `/me`, `/firms/{id}`, `/firms/{id}/branding`, `/firms/{id}/companies`
  (busca, filtro por risco, cursor), `/companies/{id}`; semáforo de risco; erros padronizados;
  cabeçalhos de segurança; logs estruturados com CNPJ mascarado.
- Testes de isolamento (SPEC §19.2) pela API e direto no SQL com o usuário da aplicação.

### Etapa 2 — Motor de regras (`packages/tax-engine` 0.1.0)
- Schema de regras e conjuntos versionados (status draft/published/retired), carregamento YAML,
  seeds empacotados, repositórios em memória e por pasta. Parâmetros `float` são recusados.
- Resolver por vigência, critérios, especificidade, prioridade e data (SPEC §8.4), com
  `MissingRuleError` para regra obrigatória ausente.
- `Engine.calculate_item`, `compare_regimes` (simples_padrao × simples_hibrido × regular, créditos
  por regime do fornecedor, crédito transferido a clientes B2B, fatores),
  `price_for_target_margin` e `margin_at_price` (modo por_fora/por_dentro definido por regra).
- Todo resultado traz `engine_version`, `rule_set_version`, `trace` e `warnings`.
- Seed `example_2027` (EXEMPLO) com fase de testes 2026, redução, isenção, Simples, crédito,
  arredondamento e modo de preço. Catálogo em `docs/rules/engine-rules.md`.
- 114 testes (unitários, de propriedade com hypothesis e 12 casos golden); cobertura 99,86%;
  `mypy --strict` limpo; instalável isoladamente.
- O gerador sintético passou a destacar CBS/IBS usando o próprio motor (fonte única de regras).
- Identidade visual Immanu'AI registrada em `docs/brand/`.

### Etapa 1 — Gerador de dados sintéticos
- `tools/synthetic-data` (membro do workspace): CLI `python -m synthetic_data` com `generate`,
  `generate-portfolio` e `list-profiles`; determinístico por `--seed`.
- CNPJ (validação aceita o formato alfanumérico) e chave de acesso com dígitos verificadores.
- 5 perfis setoriais em YAML: padaria, oficina mecânica, clínica odontológica, distribuidora,
  software house (faturamento, sazonalidade, catálogo, fornecedores por regime, taxa de erros).
- XML de NF-e/NFC-e com grupo `IBSCBS` (estrutura da NT 2025.002-RTC) e NFS-e simplificada
  (layout próprio). Alíquotas de destaque são EXEMPLO e ficam em YAML.
- Erros intencionais (VAL-003/004/006/008/010) registrados no `manifest.json`.
- Aceite: carteira de 25 empresas × 6 meses (8.114 notas) em ~8 s; duas execuções com a mesma
  semente geram arquivos idênticos; 100% dos CNPJs e chaves válidos.
- Porta do PostgreSQL no host configurável (`POSTGRES_HOST_PORT`, padrão 5434).

### Etapa 0 — Fundação
- Monorepo com a estrutura da SPEC §6, gerenciado como workspace uv (ADR-010).
- `packages/tax-engine` (esqueleto, teste que proíbe `float`) e `apps/api` (FastAPI com `/api/v1/health`).
- `ruff`, `mypy --strict` e `pytest` configurados na raiz.
- `docker-compose.yml` com PostgreSQL 16 e Redis 7; usuário de banco da aplicação sem `BYPASSRLS`
  e separado do dono das tabelas.
- CI no GitHub Actions (lint, formatação, tipos, testes, cobertura ≥ 90% no tax-engine).
- ADRs 001 a 010.
