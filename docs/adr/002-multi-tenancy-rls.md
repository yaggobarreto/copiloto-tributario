# ADR-002: Multi-tenancy hierárquico com RLS no PostgreSQL

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

Os dados de cada empresa cliente precisam ficar isolados, inclusive se houver bug na API. É requisito de LGPD.

## Decisão

Hierarquia escritório → empresa → usuário. Toda tabela de negócio tem `company_id` e política RLS (`ENABLE` + `FORCE`). A API define `app.company_ids` por requisição com `SET LOCAL`. A aplicação usa um usuário de banco sem `BYPASSRLS` e que não é dono das tabelas; migrações usam o usuário dono.

## Consequências

Isolamento garantido no banco como segunda barreira. Testes de isolamento obrigatórios. Consultas administrativas globais exigem caminho próprio e auditado.
