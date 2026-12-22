# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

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
